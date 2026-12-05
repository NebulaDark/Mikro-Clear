"""Представление статуса в изолированной среде Telegram Widgets."""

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
 <div class="item"><div class="key">RouterOS API</div><div class="value" id="router">Нет данных</div></div>
 <div class="item"><div class="key">Время работы сервиса</div><div class="value" id="uptime">Нет данных</div></div>
 <div class="item"><div class="key">Режим защиты</div><div class="value" id="mode">Нет данных</div></div>
 <div class="item"><div class="key">Управляемые исключения</div><div class="value" id="exceptions">Нет данных</div></div>
</div>
<div>Снимок <span id="collected">Нет данных</span></div>
<div>Актуальность <span id="freshness">Нет данных</span></div>
<button id="refresh" type="button">↻ Обновить статус</button>
<div class="hint" id="hint" role="status"></div>
<script>
(function(){
const W=window.TelegramWidget||null;
const el=function(id){return document.getElementById(id);};
function parse(raw){
  try{const x=JSON.parse(raw||"null");return x&&x.v===1?x:null;}catch(e){return null;}
}
function duration(n){
  if(typeof n!=="number")return "Нет данных";
  return Math.floor(n/3600)+"ч "+Math.floor((n%3600)/60)+"м";
}
let current=null;
function freshness(){
  const stamp=current&&current.collected_at;
  const age=typeof stamp==="number"?Date.now()/1000-stamp:null;
  el("freshness").textContent=age===null?"Нет данных":
    (age>=-30&&age<=60?"Актуальны":"Требуют обновления");
}
function render(s){
  s=s||{};
  current=s;
  el("collected").textContent=typeof s.collected_at==="number"?
    new Date(s.collected_at*1000).toISOString().slice(0,19).replace("T"," ")+" UTC":"Нет данных";
  freshness();
  el("router").textContent=s.router===true?"Подключён":s.router===false?"Не подключён":"Нет данных";
  el("uptime").textContent=duration(s.uptime);
  el("mode").textContent=s.monitor===true?"Наблюдение":s.monitor===false?"Блокировка":"Нет данных";
  el("exceptions").textContent=typeof s.exceptions==="number"?String(s.exceptions):"Нет данных";
}
if(W){
  render(parse(W.chatData));
  W.onEvent("chatDataChanged",function(){render(parse(W.chatData));});
  setInterval(freshness,5000);
  el("refresh").addEventListener("click",function(){
    el("refresh").disabled=true;
    el("hint").textContent="Обновление…";
    W.request("status:v1").then(function(answer){
      el("refresh").disabled=false;
      const state=parse(answer.result);
      if(state&&!state.error){
        render(state);el("hint").textContent=state.collected_at?"Статус обновлён":"Нет данных";
      }else{el("hint").textContent="Не удалось обновить статус";}
    },function(error){
      el("refresh").disabled=false;
      const labels={RATE_LIMITED:"Слишком частые запросы",TIMEOUT:"Бот не ответил вовремя",
        NOT_ALLOWED:"Запрос недоступен. Используйте /widget text"};
      el("hint").textContent=labels[error.code]||"Не удалось связаться с ботом";
    });
  });
  W.ready();
}else{el("refresh").disabled=true;el("hint").textContent="Используйте /widget text в личном чате";}
})();
</script></body></html>"""
