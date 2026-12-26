const assert = require("node:assert/strict");
const {execFileSync} = require("node:child_process");
const path = require("node:path");
const dir = path.join(__dirname, "../custom_components/casa_irrigation");
const data = JSON.parse(execFileSync("python",["-c",`
import json,logic,datetime
ids = list("abcdefgh")
c = logic.checked(logic.defaults(ids), ids)
c["zones"][0].update(photo="/local/kert/terasz.jpg", adjust=False, rule="interval")
now = datetime.datetime(2027,1,4,5)
c["week"][0]["morning"]=True
print(json.dumps(dict(cfg=c,states=dict.fromkeys(ids,"off"),names=dict.fromkeys(ids,"Kert & <fa>"),
    plan=logic.calendar(c,now,None,{}),forecast={},decision=[100,"ok"],now=now.isoformat(),
    history=[dict(kind="end",zone="a",minutes=5,litres=25,saved=5,final=True,at=now.isoformat(),text="OK")])))
`],{cwd:dir}));
global.HTMLElement = class { attachShadow(){this.shadowRoot={querySelector:s=>s==="#remaining"?null:{}}} };
let Panel;
global.customElements = {get(){},define(_,cls){Panel=cls}};
require(path.join(dir,"panel.js"));
const panel=new Panel();
Object.assign(panel,{h:{states:{},services:{}},s:data,c:structuredClone(data.cfg),openZone:"a"});
for(const [tab,phrase] of ["Téli szünet","terasz.jpg","Hét nap","Tiltási határok","25 l","Fagyveszély"].entries()){
  panel.tab=tab;
  panel.render();
  const html=panel.shadowRoot.innerHTML;
  assert(html.includes(phrase),phrase);
  assert(!html.includes("<fa>"));
  assert(!html.includes('data-a="run"'));
}
console.log("6 pages OK");
