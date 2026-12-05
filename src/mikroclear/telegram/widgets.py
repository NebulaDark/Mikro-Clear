"""Read-only Telegram HTML widget support (Bot API 10.4+).

All RouterOS/SELKS data is supplied by an existing in-process status snapshot.
Widgets never call a network endpoint directly or perform infrastructure writes.
"""

from __future__ import annotations

import json
import zlib
from typing import Any, Callable

from mikroclear.bot.auth import BotAuth
from mikroclear.bot.settings import BotSettings
from mikroclear.telegram.commands import raise_for_retryable_delivery
from mikroclear.telegram.notify import TelegramSendResult, _post_telegram_method


STATUS_WIDGET_HTML = """<!doctype html>
<html lang="ru"><head><meta charset="utf-8">
<style>
body{margin:0;padding:13px;font:14px sans-serif;color:var(--tg-theme-text-color,#202124)}
h3{margin:0 0 4px;font-size:16px}
small,.hint{color:var(--tg-theme-hint-color,#858585)}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:8px;margin:12px 0}
.item{border:1px solid var(--tg-theme-hint-color,#aaa);border-radius:9px;padding:9px}
.key{font-size:12px;opacity:.8;margin-bottom:5px}
.value{font-size:14px;font-weight:600;overflow-wrap:anywhere}
button{border:0;border-radius:9px;background:var(--tg-theme-button-color,#2481cc);
color:var(--tg-theme-button-text-color,#fff);padding:11px;width:100%;font-weight:600}
.hint{font-size:11px;margin-top:8px}
</style></head>
<body>
<h3>🛡 Mikro-Clear</h3><small>Безопасность сети · только просмотр</small>
<div class="grid">
 <div class="item"><div class="key">RouterOS API</div><div class="value" id="router">—</div></div>
 <div class="item"><div class="key">Время работы сервиса</div><div class="value" id="uptime">—</div></div>
 <div class="item"><div class="key">Режим защиты</div><div class="value" id="mode">—</div></div>
 <div class="item"><div class="key">Управляемые исключения</div><div class="value" id="exceptions">—</div></div>
</div>
<button id="refresh" type="button">↻ Обновить статус</button>
<div class="hint" id="hint">Данные получены от Mikro-Clear</div>
<script>
(function(){
const W=window.TelegramWidget||null;
const el=function(id){return document.getElementById(id);};
function parse(raw){
  try{const x=JSON.parse(raw||"null");return x&&x.v===1?x:null;}catch(e){return null;}
}
function duration(n){
  if(typeof n!=="number")return "—";
  return Math.floor(n/3600)+"ч "+Math.floor((n%3600)/60)+"м";
}
function render(s){
  if(!s||s.error){el("hint").textContent="Статус недоступен";return;}
  el("router").textContent=s.router?"Подключён":"Не подключён";
  el("uptime").textContent=duration(s.uptime);
  el("mode").textContent=s.monitor?"Наблюдение":"Блокировка";
  el("exceptions").textContent=String(s.exceptions);
}
if(W){
  render(parse(W.chatData));
  W.onEvent("chatDataChanged",function(){render(parse(W.chatData));});
  el("refresh").addEventListener("click",function(){
    el("hint").textContent="Обновление…";
    W.request("status:v1").then(function(answer){
      const state=parse(answer.result);
      if(state&&!state.error){
        render(state);el("hint").textContent="Статус обновлён";
      }else{el("hint").textContent="Не удалось обновить статус";}
    },function(){el("hint").textContent="Ошибка соединения с ботом";});
  });
  W.ready();
}else{el("hint").textContent="Откройте виджет в Telegram";}
})();
</script></body></html>"""


def _check_utf8_limit(name: str, value: str, limit: int) -> None:
    if "\x00" in value or len(value.encode("utf-8")) > limit:
        raise ValueError(f"{name} exceeds Telegram widget limit or contains NUL")


def status_widget_data(snapshot: Any) -> str:
    """Serialize a small allowlisted, non-sensitive runtime snapshot."""
    state = {
        "v": 1,
        "router": bool(snapshot.routeros_connected),
        "uptime": max(0, int(snapshot.uptime_seconds)),
        "monitor": bool(snapshot.monitor_only),
        "exceptions": max(0, int(snapshot.managed_whitelist_count)),
    }
    encoded = json.dumps(state, ensure_ascii=False, separators=(",", ":"))
    _check_utf8_limit("chat_data", encoded, 1024)
    return encoded


def validate_widget_html(html: str) -> None:
    """Enforce both documented size limits before talking to Telegram."""
    _check_utf8_limit("html", html, 32768)
    if len(zlib.compress(html.encode("utf-8"), level=9)) > 4096:
        raise ValueError("html exceeds compressed Telegram widget limit")


def send_status_widget(
    token: str,
    chat_id: str,
    state: str,
    timeout: int = 10,
    *,
    caption: str = "Mikro-Clear · оперативное состояние",
) -> TelegramSendResult:
    validate_widget_html(STATUS_WIDGET_HTML)
    _check_utf8_limit("chat_data", state, 1024)
    return _post_telegram_method(
        token,
        "sendWidget",
        {
            "chat_id": chat_id,
            "html": STATUS_WIDGET_HTML,
            "chat_data": state,
            "allow_queries": "true",
            "is_shared": "false",
            "protect_content": "true",
            "caption": caption,
        },
        timeout,
    )


def answer_status_widget_query(
    token: str,
    query_id: str,
    data: str,
    timeout: int = 5,
) -> TelegramSendResult:
    _check_utf8_limit("data", data, 1024)
    return _post_telegram_method(
        token,
        "answerWidgetQuery",
        {"widget_query_id": query_id, "data": data},
        timeout,
    )


def edit_status_widget_data(
    token: str,
    chat_id: str,
    message_id: int,
    state: str,
    timeout: int = 10,
) -> TelegramSendResult:
    _check_utf8_limit("chat_data", state, 1024)
    return _post_telegram_method(
        token,
        "editMessageWidgetData",
        {
            "chat_id": chat_id,
            "message_id": int(message_id),
            "chat_data": state,
        },
        timeout,
    )


class TelegramStatusWidgetHandler:
    """Feature-gated private-chat control plane for read-only status widgets."""

    def __init__(
        self,
        *,
        bot_settings: BotSettings,
        status_snapshot_factory: Callable[[], Any],
        log: Callable[[str], None],
        send_widget: Callable[..., TelegramSendResult] = send_status_widget,
        answer_query: Callable[..., TelegramSendResult] = answer_status_widget_query,
        edit_data: Callable[..., TelegramSendResult] = edit_status_widget_data,
    ) -> None:
        self.bot_settings = bot_settings
        self.status_snapshot_factory = status_snapshot_factory
        self.log = log
        self.send_widget = send_widget
        self.answer_query = answer_query
        self.edit_data = edit_data

    @property
    def enabled(self) -> bool:
        return self.bot_settings.enable and "widgets" in self.bot_settings.modules

    @staticmethod
    def _private_authorized(
        chat_id: str, user_id: str, chat_type: str, auth: BotAuth
    ) -> bool:
        return bool(
            chat_type == "private"
            and chat_id
            and chat_id == user_id
            and auth.can_read(chat_id)
        )

    def handle_message(
        self,
        *,
        text: Any,
        chat_id: str,
        user_id: str,
        chat_type: str,
        auth: BotAuth,
        token: str,
        timeout: int,
    ) -> bool:
        command = str(text or "").strip().split(" ", 1)[0].split("@", 1)[0].lower()
        if command != "/widget" or not self.enabled:
            return False
        if not self._private_authorized(chat_id, user_id, chat_type, auth):
            self.log("Rejected unauthorized or non-private Telegram widget request")
            return True

        try:
            state = status_widget_data(self.status_snapshot_factory())
        except Exception as exc:
            self.log(f"Telegram widget snapshot error: {type(exc).__name__}")
            return True
        result = self.send_widget(
            token=token,
            chat_id=chat_id,
            state=state,
            timeout=timeout,
        )
        raise_for_retryable_delivery(result)
        if not result.ok:
            self.log(f"Telegram sendWidget rejected: HTTP {result.status_code}")
        return True

    def handle_query(
        self,
        query: dict[str, Any],
        *,
        auth: BotAuth,
        token: str,
        timeout: int,
    ) -> bool:
        if not self.enabled:
            return False
        query_id = str(query.get("id") or "")
        if not query_id:
            return True

        chat = query.get("chat") or {}
        user = query.get("from") or {}
        chat_id = str(chat.get("id") or "")
        user_id = str(user.get("id") or "")

        authorized = self._private_authorized(
            chat_id, user_id, str(chat.get("type") or ""), auth
        )
        request_type = query.get("type") or {}
        if not authorized:
            self.log("Rejected unauthorized Telegram widget query")
            answer = '{"error":"unauthorized"}'
            state = None
        elif (
            query.get("data") != "status:v1"
            or not isinstance(request_type, dict)
            or request_type.get("type") != "data"
            or "wallet_card" in request_type
        ):
            answer = '{"error":"unsupported"}'
            state = None
        else:
            try:
                state = status_widget_data(self.status_snapshot_factory())
                answer = state
            except Exception as exc:
                self.log(f"Telegram widget query snapshot error: {type(exc).__name__}")
                answer = '{"error":"unavailable"}'
                state = None

        # A widget query has a strict 15-second deadline. Respond before editing
        # persistent widget state; edits are deliberately best-effort only.
        response = self.answer_query(
            token=token,
            query_id=query_id,
            data=answer,
            timeout=min(max(1, timeout), 5),
        )
        raise_for_retryable_delivery(response)
        if not response.ok:
            self.log(f"Telegram answerWidgetQuery rejected: HTTP {response.status_code}")
            return True

        message_id = query.get("message_id")
        if state is not None and message_id is not None:
            try:
                updated = self.edit_data(
                    token=token,
                    chat_id=chat_id,
                    message_id=int(message_id),
                    state=state,
                    timeout=timeout,
                )
                if not updated.ok:
                    self.log(f"Telegram widget state edit rejected: HTTP {updated.status_code}")
            except Exception as exc:
                self.log(f"Telegram widget state edit error: {type(exc).__name__}")
        return True


__all__ = [
    "STATUS_WIDGET_HTML",
    "TelegramStatusWidgetHandler",
    "answer_status_widget_query",
    "edit_status_widget_data",
    "send_status_widget",
    "status_widget_data",
    "validate_widget_html",
]
