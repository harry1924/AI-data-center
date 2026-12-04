/* Draw the offline gallery with SVG. The research data arrive as JSON from the
   workbook compiler; all drawing and browser PNG operations happen here. */
const gallery = JSON.parse(document.getElementById('gallery-data').textContent);
const ns = 'http://www.w3.org/2000/svg';
const font = 'Arial,"Microsoft YaHei","Noto Sans CJK SC","PingFang SC",sans-serif';
const textSize = 14 * 4 / 3;
const measure = document.createElement('canvas').getContext('2d');
measure.font = `${textSize}px ${font}`;

function svgElement(parent, tag, attrs, content) {
  const el = document.createElementNS(ns, tag);
  Object.entries(attrs).forEach(([key, value]) => el.setAttribute(key, value));
  if (content !== undefined) el.textContent = content;
  parent.append(el);
  return el;
}

function tickBounds(figure) {
  const values = [0, ...figure.series.flatMap(s => s.values.filter(x => x !== null))];
  if (figure.stacked) {
    const bars = figure.series.filter(s => s.kind === 'column');
    for (let i = 0; i < figure.labels.length; i++) {
      values.push(bars.reduce((acc, s) => acc + Math.max(0, s.values[i]), 0));
      values.push(bars.reduce((acc, s) => acc + Math.min(0, s.values[i]), 0));
    }
  }
  const minimum = Math.min(...values), maximum = Math.max(...values);
  const target = (maximum - minimum) / 6 || 1;
  const base = 10 ** Math.floor(Math.log10(target));
  const step = [1, 2, 2.5, 5, 10].map(x => x * base).find(x => x >= target - 1e-12);
  const l = Math.floor(minimum / step + 1e-12);
  const h = Math.max(l + 1, Math.ceil(maximum / step - 1e-12));
  let precision = Math.max(0, -Math.floor(Math.log10(step)));
  if (Math.abs(step * 10 ** precision - Math.round(step * 10 ** precision)) > 1e-9) precision++;
  return {lo:l * step, hi:h * step, ticks:Array.from({length:h-l+1},(_,i)=>(l+i)*step), precision};
}

function renderFigure(figure) {
  const box = document.getElementById(figure.id).querySelector('figure');
  const svg = svgElement(box, 'svg', {
    xmlns:ns, viewBox:'0 0 600 400', role:'img', 'aria-label':figure.title, 'data-report-chart':'',
  });
  svgElement(svg,'rect',{width:600,height:400,fill:'#FFFFFF'});
  const text = (x, y, label, role='label', anchor='start') =>
    svgElement(svg,'text',{x,y,'text-anchor':anchor,'data-chart-role':role},label);
  const stroke = (x1,y1,x2,y2,role,attrs={}) =>
    svgElement(svg,'line',{x1,y1,x2,y2,'data-chart-role':role,...attrs});
  text(300,23,figure.title,'title','middle');

  const slots = figure.series.map(s => 30 + measure.measureText(s.label).width + 15);
  let slotStart = (600 - slots.reduce((a, b) => a + b, 0) + 15)/2;
  figure.series.forEach((s,i) => {
    if (s.kind === 'column') {
      svgElement(svg,'rect',{x:slotStart,y:40,width:21,height:10,fill:s.color});
    } else {
      stroke(slotStart,45,slotStart+21,45,'legend',{stroke:s.color,'stroke-width':2.9});
    }
    text(slotStart+26,51,s.label,'legend');
    slotStart += slots[i];
  });
  const {lo,hi,ticks,precision} = tickBounds(figure);
  const tickLabels = ticks.map(t => t.toFixed(precision));
  const maxLabel = Math.max(...tickLabels.map(t => measure.measureText(t).width));
  const unitSize = measure.measureText(figure.unit).width;
  const left = Math.max(12 + maxLabel, 9 + unitSize / 2 + maxLabel / 2);
  const top = 90, right = 595, bottom = 366;
  const gap = (right-left)/Math.max(1,figure.stacked ? figure.labels.length : figure.labels.length-1);
  const xpos = i => left + (i+(figure.stacked ? .5 : 0))*gap;
  const ypos = amount => top + (hi-amount)*(bottom-top)/(hi-lo);

  text(Math.max(4+unitSize/2,left-10-maxLabel/2),73,figure.unit,'unit','middle');
  stroke(left,bottom,right,bottom,'axis');
  stroke(left,top,left,bottom,'axis');
  if (lo < 0 && hi > 0) stroke(left,ypos(0),right,ypos(0),'zero',{stroke:'#BCD2E7','stroke-width':1});
  ticks.forEach((tick, i) => {
    const y = ypos(tick);
    stroke(left-5,y,left,y,'tick');
    text(left-9,y+6,tickLabels[i],'tick-label','end');
  });
  figure.labels.forEach((label,i) => {
    if (!figure.ticks.includes(i)) return;
    const x = xpos(i), half = measure.measureText(label).width/2 + 1;
    stroke(x,bottom,x,bottom+6,'tick');
    text(Math.max(4+half,Math.min(x,596-half)),figure.step > 1 ? 393 : 396,label,'tick-label','middle');
  });
  const pos = figure.labels.map(() => 0);
  const neg = figure.labels.map(() => 0);
  for (const s of figure.series) {
    if (s.kind === 'column') {
      s.values.forEach((value,i) => {
        if (value === null || value === 0) return;
        const bases = value >= 0 ? pos : neg, y0 = ypos(bases[i]);
        bases[i] += value;
        const y1 = ypos(bases[i]);
        svgElement(svg,'rect',{x:xpos(i)-gap*.34,y:Math.min(y0,y1),
          width:gap*.68,height:Math.abs(y1-y0),fill:s.color,'data-series':s.key});
      });
      continue;
    }
    let segments = [{kind:'solid', paths:[]}];
    for (let i=1; i<s.values.length; i++) {
      if (s.values[i-1] === null || s.values[i] === null) continue;
      const type = figure.future[i] && !figure.stacked ? 'forecast' : 'solid';
      let current = segments.at(-1);
      if (current.kind !== type) {
        current = {kind:type,paths:[]};
        segments.push(current);
      }
      const start = `${xpos(i-1).toFixed(2)},${ypos(s.values[i-1]).toFixed(2)}`;
      const end = `${xpos(i).toFixed(2)},${ypos(s.values[i]).toFixed(2)}`;
      const previous = current.paths.at(-1);
      if (previous && previous.end === start) {
        previous.commands.push(`L${end}`);
        previous.end = end;
      } else {
        current.paths.push({commands:[`M${start}`,`L${end}`],end});
      }
    }
    for (const section of segments) {
      for (const segment of section.paths) {
        svgElement(svg,'path',{d:segment.commands.join(' '),fill:'none',stroke:s.color,'stroke-width':2.9,
          'stroke-dasharray':section.kind==='forecast'?'9 5':'none','stroke-linejoin':'round','data-series':s.key});
      }
    }
  }
}

for (const chart of gallery) renderFigure(chart);


const charts = [...document.querySelectorAll('article')];
const status = document.getElementById('status');
const encoder = new TextEncoder();
const pngSignature = new Uint8Array([137,80,78,71,13,10,26,10]);
const crcTable = Uint32Array.from({length:256},(_,i)=>{
  for(let k=0;k<8;k++) i=i&1?(0xedb88320^(i>>>1)):i>>>1;
  return i>>>0;
});
function crc32(bytes){
  let c=0xffffffff;
  for(const b of bytes) c=crcTable[(c^b)&255]^(c>>>8);
  return (c^0xffffffff)>>>0;
}
async function at300dpi(blob){
  const input=new Uint8Array(await blob.arrayBuffer());
  const density=new Uint8Array(21), view=new DataView(density.buffer);
  view.setUint32(0,9);
  density.set(encoder.encode('pHYs'),4);
  view.setUint32(8,11811);view.setUint32(12,11811);density[16]=1;
  view.setUint32(17,crc32(density.subarray(4,17)));
  const inputView=new DataView(input.buffer);
  const pieces=[pngSignature];
  for(let i=8;i<input.length;){
    const len=inputView.getUint32(i)+12;
    const kind=String.fromCharCode(...input.subarray(i+4,i+8));
    if(kind!=='pHYs') pieces.push(input.subarray(i,i+len));
    if(kind==='IHDR') pieces.push(density);
    i+=len;
  }
  return new Blob(pieces,{type:'image/png'});
}
async function render(card){
  await document.fonts.ready;
  const svg=card.querySelector('svg'), copy=svg.cloneNode(true);
  copy.setAttribute('width','1417');copy.setAttribute('height','945');
  const originals=[svg,...svg.querySelectorAll('*')], copies=[copy,...copy.querySelectorAll('*')];
  let keys=['font-family','font-size','font-weight','fill','stroke','stroke-width','text-anchor','font-variant-numeric'];
  originals.forEach((node,i)=>{
    const style=getComputedStyle(node);
    keys.forEach(k=>copies[i].style.setProperty(k,style.getPropertyValue(k)));
  });
  const source=new XMLSerializer().serializeToString(copy);
  const url=URL.createObjectURL(new Blob([source],{type:'image/svg+xml;charset=utf-8'}));
  try{
    const image=new Image();
    image.src=url;
    await image.decode();
    const canvas=document.createElement('canvas');
    canvas.width=1417;canvas.height=945;
    const ctx=canvas.getContext('2d');
    ctx.fillStyle='#fff';ctx.fillRect(0,0,1417,945);
    ctx.drawImage(image,0,0,1417,945);
    const png=await new Promise((resolve,reject)=>canvas.toBlob(b=>b?resolve(b):reject(new Error('无法生成图片')),'image/png'));
    return await at300dpi(png);
  }finally{URL.revokeObjectURL(url);}
}
function save(blob,name){
  const url=URL.createObjectURL(blob), link=document.createElement('a');
  link.href=url;link.download=name;
  document.body.append(link);link.click();link.remove();
  setTimeout(()=>URL.revokeObjectURL(url),1500);
}
function nameFor(card){
  const title=card.querySelector('svg').getAttribute('aria-label').replace(/[\\/:*?"<>|]/g,'-');
  return card.id+' '+title+'.png';
}
function storedZip(entries){
  const chunks=[], directory=[];
  let offset=0, directorySize=0;
  const allocate=n=>{const bytes=new Uint8Array(n);return {bytes,view:new DataView(bytes.buffer)};};
  for(const entry of entries){
    const name=encoder.encode(entry.name);
    const checksum=crc32(entry.data), size=entry.data.length;
    const local=allocate(30), cent=allocate(46);
    local.view.setUint32(0,0x04034b50,true);local.view.setUint16(4,20,true);
    local.view.setUint16(6,2048,true);local.view.setUint16(12,33,true);
    local.view.setUint32(14,checksum,true);local.view.setUint32(18,size,true);
    local.view.setUint32(22,size,true);local.view.setUint16(26,name.length,true);
    cent.view.setUint32(0,0x02014b50,true);cent.view.setUint16(4,20,true);
    cent.view.setUint16(6,20,true);cent.view.setUint16(8,2048,true);cent.view.setUint16(14,33,true);
    cent.view.setUint32(16,checksum,true);cent.view.setUint32(20,size,true);
    cent.view.setUint32(24,size,true);cent.view.setUint16(28,name.length,true);
    cent.view.setUint32(42,offset,true);
    chunks.push(local.bytes,name,entry.data);directory.push(cent.bytes,name);
    offset+=30+name.length+size;directorySize+=46+name.length;
  }
  const end=allocate(22);
  end.view.setUint32(0,0x06054b50,true);end.view.setUint16(8,entries.length,true);
  end.view.setUint16(10,entries.length,true);end.view.setUint32(12,directorySize,true);
  end.view.setUint32(16,offset,true);
  return new Blob([...chunks,...directory,end.bytes],{type:'application/zip'});
}
document.querySelector('#layout').onclick=e=>{
  const single=document.body.classList.toggle('single');
  e.currentTarget.setAttribute('aria-pressed',String(single));
  e.currentTarget.textContent=single?'双列显示':'单列显示';
};
document.querySelector('#all').onclick=async e=>{
  const button=e.currentTarget;
  button.disabled=true;status.textContent='正在生成图表';
  try{
    const files=[];
    for(const card of charts) files.push({name:nameFor(card),data:new Uint8Array(await (await render(card)).arrayBuffer())});
    save(storedZip(files),'AI股票财富效应图集.zip');
    status.textContent='批量下载已生成';
  }catch(error){status.textContent='批量下载失败。'+error.message;}
  finally{button.disabled=false;}
};
for(const card of charts){
  const result=card.querySelector('[role=status]');
  card.querySelector('[data-download]').onclick=async()=>{
    try{save(await render(card),nameFor(card));result.textContent='下载已生成';}
    catch(error){result.textContent='下载失败。'+error.message;}
  };
  card.querySelector('[data-copy]').onclick=async()=>{
    try{
      if(!navigator.clipboard?.write||!window.ClipboardItem) throw new Error('当前浏览器未开放图片剪贴板。可使用下载 PNG。');
      await navigator.clipboard.write([new ClipboardItem({'image/png':render(card)})]);
      result.textContent='已复制图片';
    }catch(error){result.textContent='复制失败。'+error.message;}
  };
}
