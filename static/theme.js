// Design and light/dark choice. Loaded in <head> before the page is drawn, so the wrong look never flashes.
// Nothing is stored until someone presses a button; the choice then stays in this browser (localStorage).
{
const root=document.documentElement,DESIGNS=["bog","original","original-bog"],COLORS={bog:["#213f8f","#1b1c1f"],original:["#1d3f9e","#1d3f9e"]};
const get=k=>{try{return localStorage.getItem(k)}catch(e){return null}},put=(k,v)=>{try{localStorage.setItem(k,v)}catch(e){}};
const sys=matchMedia("(prefers-color-scheme: dark)");
let design=DESIGNS.includes(get("blabog_design"))?get("blabog_design"):"bog",theme=["light","dark"].includes(get("blabog_theme"))?get("blabog_theme"):null;
const dark=()=>theme?theme==="dark":sys.matches;
function draw(){
  const base=design==="bog"?"bog":"original";
  root.dataset.design=base;root.toggleAttribute("data-books",design!=="original");
  if(theme)root.dataset.theme=theme;else delete root.dataset.theme;
  document.querySelector("meta[name=theme-color]")?.setAttribute("content",COLORS[base][dark()?1:0]);
  const b=document.getElementById("themeB");if(!b)return;
  b.querySelector("span").textContent=dark()?"Lys":"Mørk";b.setAttribute("aria-label",dark()?"Skift til lys visning":"Skift til mørk visning");
  document.querySelectorAll("[data-pick]").forEach(p=>p.setAttribute("aria-pressed",p.dataset.pick===design));
}
draw();
sys.addEventListener("change",draw);
document.addEventListener("DOMContentLoaded",()=>{
  draw();
  const btn=document.getElementById("designB"),menu=document.getElementById("designM"),open=o=>{menu.hidden=!o;btn.setAttribute("aria-expanded",o);menu.style.translate="";if(o){const x=menu.getBoundingClientRect().left;if(x<8)menu.style.translate=(8-x)+"px"}};
  document.getElementById("themeB").addEventListener("click",()=>{theme=dark()?"light":"dark";put("blabog_theme",theme);draw()});
  btn.addEventListener("click",()=>open(menu.hidden));
  menu.addEventListener("click",e=>{const p=e.target.closest("[data-pick]");if(!p)return;design=p.dataset.pick;put("blabog_design",design);draw();open(false);btn.focus();document.dispatchEvent(new Event("designchange"))});
  document.addEventListener("click",e=>{if(!e.target.closest(".dsg"))open(false)});
  document.addEventListener("keydown",e=>{if(e.key==="Escape"&&!menu.hidden){open(false);btn.focus()}});
  // small screens: the new design folds classes and menu behind one button
  const mb=document.getElementById("menuB"),cover=document.querySelector(".cover"),fold=o=>{cover.classList.toggle("open",o);mb.setAttribute("aria-expanded",o)};
  mb.addEventListener("click",()=>fold(!cover.classList.contains("open")));
  cover.addEventListener("click",e=>{if(e.target.closest(".nav a,.tabs a,.brand"))fold(false)});
});
}
