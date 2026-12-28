"use strict";
(() => {
 const current = document.getElementById("risk-current"), fallback = document.getElementById("risk-unavailable");
 if (!current || !fallback) return;
 function check(){
  const now=Date.now(), expires=Date.parse(current.dataset.expires), fetched=Date.parse(current.dataset.fetched);
  const fresh=Number.isFinite(expires) && Number.isFinite(fetched) && now>=fetched && now<expires;
  current.hidden=!fresh; fallback.hidden=fresh;
 }
 check(); setInterval(check,60000);
})();
