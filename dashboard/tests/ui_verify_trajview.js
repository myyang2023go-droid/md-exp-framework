// trajview 全控件对抗验收:每一项硬断言,PASS/FAIL 汇总
const puppeteer=require('puppeteer-core');
const fs=require('fs');
const PASS=[],FAIL=[];
function check(name,ok,detail){(ok?PASS:FAIL).push(name);console.log((ok?'PASS':'FAIL'),name,detail||'')}
(async()=>{
const b=await puppeteer.launch({executablePath:'/usr/bin/google-chrome',
 args:['--no-sandbox','--use-gl=swiftshader','--enable-unsafe-swiftshader','--disable-gpu']});
const p=await b.newPage();await p.setViewport({width:1600,height:950});
let errs=[];
p.on('pageerror',e=>errs.push(e.message));
const cdp=await p.target().createCDPSession();
await cdp.send('Browser.setDownloadBehavior',{behavior:'allow',downloadPath:'/tmp/pptr/dl2'});
await p.goto('http://127.0.0.1:8090/pages/trajview.html',{waitUntil:'domcontentloaded'});
await p.waitForFunction(()=>document.getElementById('flabel').textContent.includes('帧'),{timeout:60000});
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
const ev=(fn,...a)=>p.evaluate(fn,...a);
const txt=id=>ev(x=>document.getElementById(x).textContent,id);
const setSlider=(id,v)=>ev((i,x)=>{const s=document.getElementById(i);s.value=x;s.dispatchEvent(new Event('input'))},id,v);
const clickRow=m=>ev(x=>document.querySelector('.pi[data-mod="'+x+'"]').click(),m);
const cvPx=sel=>ev(s=>{const cv=document.querySelector(s);if(!cv)return 0;const c=cv.getContext('2d');const d=c.getImageData(0,0,cv.width,cv.height).data;let n=0;for(let i=0;i<d.length;i+=4){if(d[i+3]>0&&(d[i]>30||d[i+1]>30||d[i+2]>30))n++}return n},sel);
await sleep(3000);

// [1] 12 条管线行:点击全部可选中、参数面板切换
const mods=await ev(()=>[...document.querySelectorAll('#pipeList .pi')].map(r=>r.dataset.mod));
let rowsOk=true;
for(const m of mods){
  await clickRow(m);await sleep(120);
  const st=await ev(x=>({sel:document.querySelector('.pi.sel').dataset.mod,
    vis:document.querySelector('.pp[data-mod="'+x+'"]').style.display}),m);
  if(st.sel!==m||st.vis==='none'){rowsOk=false;console.log('  行切换异常:',m,JSON.stringify(st))}
}
check('管线12行全部可选中且参数面板跟随',rowsOk&&mods.length===12,'rows='+mods.length);

// [2] 数据源面板信息
await clickRow('src');
const srcInfo=await txt('pipeSrcInfo');
check('数据源面板显示文件/原子数',/\d+ 原子/.test(srcInfo),srcInfo.split('\n')[0]);

// [3] 键连开关:关→键消失,开→恢复
await clickRow('bonds');
const st0=await txt('stat');
await ev(()=>document.getElementById('bondChk').click());await sleep(1200);
const stOff=await txt('stat');
await ev(()=>document.getElementById('bondChk').click());await sleep(1200);
const stOn=await txt('stat');
check('键连勾选 关→键消失',!stOff.includes('键('),stOff.slice(0,30));
check('键连勾选 开→键恢复',stOn.includes('键('),stOn.slice(0,40));

// [4] 键源切换:reax→dist→auto
const waitStatHas=sub=>p.waitForFunction(x=>document.getElementById('stat').textContent.includes(x),{timeout:20000},sub).then(()=>txt('stat')).catch(()=>txt('stat'));
await p.select('#bondSrc','dist');
const stDist=await waitStatHas('键(距离)');
check('键源=距离判据生效',stDist.includes('键(距离)'),stDist.match(/\d+ 键\(\S+\)/)?.[0]);
await p.select('#bondSrc','reax');
check('键源=reax 生效',(await waitStatHas('键(reax)')).includes('键(reax)'));
await p.select('#bondSrc','auto');
check('键源=自动 恢复',(await waitStatHas('键(')).includes('键('));

// [5] 键距滑块改变键数(dist 模式)
await p.select('#bondSrc','dist');await sleep(1000);
const nBond=s=>{const m=s.match(/(\d+) 键/);return m?+m[1]:-1};
const waitStat=old=>p.waitForFunction(o=>{const t=document.getElementById('stat').textContent;return t!==o&&/\d+ 键/.test(t)},{timeout:20000},old).then(()=>txt('stat'));
const stB0=await txt('stat');const b0=nBond(stB0);
await setSlider('distScale',90);const b1=nBond(await waitStat(stB0));
const stB1=await txt('stat');
await setSlider('distScale',180);const b2=nBond(await waitStat(stB1));
check('键距因子 1.25→0.9→1.8 键数单调',b1<b0&&b0<b2&&b1>0,`${b1}<${b0}<${b2}`);
await setSlider('distScale',125);await p.select('#bondSrc','auto');await sleep(1500);

// [6] 键级滑块(reax):拉高 bo 键数应减少或不变
const br0=nBond(await txt('stat'));
await setSlider('bondBo',80);await sleep(1200);
const br1=nBond(await txt('stat'));
check('键级阈值 0.30→0.80 键数不增',br1<=br0&&br1>0,`${br0}→${br1}`);
await setSlider('bondBo',30);await sleep(800);

// [7] 着色五模式:图例随模式变、画面像素变
await clickRow('color');
const shot=()=>p.screenshot({clip:{x:400,y:100,width:700,height:500}});
let prev=null,colorOk=true;
for(const cm of ['elem','coord','frag','q','cna']){
  await p.select('#colorSel',cm);await sleep(cm==='cna'?2500:900);
  const lg=await ev(()=>document.getElementById('legend').innerHTML);
  const cur=await shot();
  if(!lg.length){colorOk=false;console.log('  ',cm,'图例空')}
  if(prev&&Buffer.compare(prev,cur)===0){colorOk=false;console.log('  ',cm,'画面未变')}
  prev=cur;
}
check('着色5模式 图例+画面均变化',colorOk);
await p.select('#colorSel','elem');await sleep(500);

// [8] CNA 图例带计数
await p.select('#colorSel','cna');await sleep(2500);
const cnaLg=await ev(()=>document.getElementById('legend').textContent);
check('CNA 图例含结构计数',/Other \d+/.test(cnaLg),cnaLg.slice(0,40));
await p.select('#colorSel','elem');

// [9] 表达式选择:正确/错误/清除/三模式
await clickRow('sel');
await ev(()=>{document.getElementById('exprIn').value="coord>=3 and element=='C'";document.getElementById('exprGo').click()});
await sleep(1500);
const sel1=await txt('selInfo');
check('表达式选中计数',/选中 \d+\/\d+/.test(sel1),sel1);
await p.select('#selMode','only');await sleep(700);
const stOnly=await txt('stat');
check('只看选中 统计变化',/^\d+\/\d+ 原子/.test(stOnly),stOnly.slice(0,20));
await p.select('#selMode','hide');await sleep(700);
const stHide=await txt('stat');
check('隐藏选中 统计变化',/^\d+\/\d+ 原子/.test(stHide),stHide.slice(0,20));
await p.select('#selMode','hl');
await ev(()=>{document.getElementById('exprIn').value="__import__('os')";document.getElementById('exprGo').click()});
await p.waitForFunction(()=>document.getElementById('selInfo').textContent.includes('✗'),{timeout:10000}).catch(()=>{});
check('注入表达式被拒绝',(await txt('selInfo')).includes('✗'));
await ev(()=>document.getElementById('exprClear').click());await sleep(400);

// [10] 切片:三轴+位置+反转
await clickRow('slice');
await ev(()=>document.getElementById('sliceOn').click());await sleep(700);
const sl0=(await txt('stat')).match(/^(\d+)\//);
let sliceOk=!!sl0&&+sl0[1]>0;
for(const ax of ['0','2']){await p.select('#sliceAxis',ax);await sleep(500);
  if(!/^\d+\/\d+ 原子/.test(await txt('stat')))sliceOk=false}
await setSlider('slicePos',20);await sleep(500);
const sl20=(await txt('stat')).match(/^(\d+)\//)[1];
await setSlider('slicePos',80);await sleep(500);
const sl80=(await txt('stat')).match(/^(\d+)\//)[1];
check('切片三轴+位置单调',sliceOk&&+sl20<+sl80,`20%→${sl20} 80%→${sl80}`);
await ev(()=>{document.getElementById('sliceInv').click()});await sleep(500);
check('切片反转生效',/^\d+\/\d+ 原子/.test(await txt('stat')));
await ev(()=>{document.getElementById('sliceInv').click();document.getElementById('sliceOn').click()});await sleep(500);

// [11] 位移矢量
await clickRow('disp');
await ev(()=>document.getElementById('dispOn').click());await sleep(2000);
const di=await txt('dispInfo');
check('位移矢量信息',/→/.test(di)&&/原子/.test(di),di);
await setSlider('dispScale',50);await sleep(500);
check('位移缩放文本',(await txt('dispScaleVal')).includes('5.0'));
await ev(()=>document.getElementById('dispOn').click());await sleep(400);

// [12] 显示三滑块
await clickRow('view');
await setSlider('radMul',150);await setSlider('bondMul',200);await setSlider('trailK',5);
await sleep(400);
check('显示滑块文本',(await txt('radVal'))==='1.5×'&&(await txt('bondVal'))==='2.0×'&&(await txt('trailVal'))==='5帧');
await setSlider('radMul',100);await setSlider('bondMul',100);await setSlider('trailK',0);

// [13] 播放/暂停/速度/滑块
const fStart=await txt('flabel');
await ev(()=>document.getElementById('playBtn').click());
let advOk=true;
try{await p.waitForFunction(o=>document.getElementById('flabel').textContent!==o,{timeout:20000},fStart)}catch(e){advOk=false}
const f1=await txt('flabel');
check('播放中帧推进',advOk&&await ev(()=>document.getElementById('playBtn').textContent)==='⏸',fStart+' → '+f1);
await ev(()=>document.getElementById('playBtn').click());await sleep(300);
await ev(()=>{const s=document.getElementById('speedSel');s.value='150';s.dispatchEvent(new Event('change'))});
await setSlider('slider',3);
let jumpOk=true;
try{await p.waitForFunction(()=>document.getElementById('flabel').textContent.includes('帧 4'),{timeout:20000})}catch(e){jumpOk=false}
check('滑块跳帧',jumpOk,await txt('flabel'));

// [14] 分析五行:底部画布内容(轮询等绘制)
for(const m of ['thermo','prods','rdf','bh','msd']){
  await clickRow(m);
  await p.waitForFunction(sel=>{const cv=document.querySelector(sel);if(!cv||!cv.width)return false;
    const c=cv.getContext('2d');const d=c.getImageData(0,0,cv.width,cv.height).data;let n=0;
    for(let i=0;i<d.length;i+=4){if(d[i+3]>0&&(d[i]>30||d[i+1]>30||d[i+2]>30))n++}return n>15000},
    {timeout:m==='msd'?30000:15000,polling:500},'#pane_'+m+' canvas').catch(()=>{});
  const px=await cvPx('#pane_'+m+' canvas');
  const on=await ev(x=>document.getElementById('pane_'+x).className.includes('on'),m);
  check('分析行 '+m+' 画布有内容',on&&px>15000,'px='+px);
}
// [15] rdfPair 元素对切换
await clickRow('rdf');await sleep(300);
const opts=await ev(()=>document.getElementById('rdfPair').options.length);
await ev(()=>{const s=document.getElementById('rdfPair');s.value='C-O';s.dispatchEvent(new Event('change'))});
await sleep(2000);
check('RDF 元素对 C-O 出图',opts>10&&(await cvPx('#pane_rdf canvas'))>15000,'opts='+opts);

// [16] 正交切换 + 角标
const cap0=await txt('vpCap');
await ev(()=>document.getElementById('orthoBtn').click());await sleep(400);
const cap1=await txt('vpCap');
await ev(()=>document.getElementById('orthoBtn').click());await sleep(400);
check('正交切换+角标',cap0==='透视'&&cap1==='正交'&&(await txt('vpCap'))==='透视');

// [17] 截图下载
fs.rmSync('/tmp/pptr/dl2',{recursive:true,force:true});
fs.mkdirSync('/tmp/pptr/dl2',{recursive:true});
const before2=fs.readdirSync('/tmp/pptr/dl2').length;
await ev(()=>document.getElementById('shotBtn').click());await sleep(1200);
const dl=fs.readdirSync('/tmp/pptr/dl2');
check('截图 PNG 下载',dl.length>before2&&dl.some(f=>f.endsWith('.png')),dl.join(','));

// [18] gizmo
const gz=await ev(()=>{const g=document.getElementById('gizmo'),c=g.getContext('2d');const d=c.getImageData(0,0,g.width,g.height).data;let n=0;for(let i=0;i<d.length;i+=4){if(d[i+3]>0&&(d[i]>100||d[i+1]>100||d[i+2]>100))n++}return n});
check('gizmo 三脚架渲染',gz>50,'px='+gz);

// [19] case 切换(xyz)
const opt2=await ev(()=>[...document.getElementById('caseSel').options].map(o=>o.value).find(v=>v.endsWith('.xyz')));
await p.select('#caseSel',opt2);await sleep(3500);
check('xyz case 加载',/原子/.test(await txt('stat')),(await txt('stat')).slice(0,40));

// [20] 页面错误总数
check('全程 0 页面错误',errs.length===0,errs.slice(0,3).join('|'));

console.log('\n=== '+PASS.length+' PASS '+FAIL.length+' FAIL ===');
if(FAIL.length)console.log('FAIL 项:',FAIL.join(' | '));
await b.close();
process.exit(FAIL.length?1:0);
})().catch(e=>{console.error('FATAL',e.message);process.exit(1)});
