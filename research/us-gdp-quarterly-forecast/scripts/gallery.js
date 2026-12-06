/* SVG chart construction. No external dependencies or network requests. */
const payload = JSON.parse(document.getElementById('chart-data').textContent);
const namespace = 'http://www.w3.org/2000/svg';
const fontFamily = 'Arial,"Microsoft YaHei","Noto Sans CJK SC","PingFang SC",sans-serif';
const ctxMeasure = document.createElement('canvas').getContext('2d');
ctxMeasure.font = `14pt ${fontFamily}`;

function element(parent, tag, attrs, content) {
  const node = document.createElementNS(namespace, tag);
  for (const [key,value] of Object.entries(attrs)) node.setAttribute(key,value);
  if (content !== undefined) node.textContent=content;
  parent.append(node);
  return node;
}

function axisRange(spec) {
  const values = spec.series.flatMap(c=>c.values.filter(v=>v!==null));
  if (!['G10a','G15a','G15b'].includes(spec.id)) values.push(0);
  if (spec.band) values.push(...spec.band.low.filter(x=>x!==null),...spec.band.high.filter(x=>x!==null));
  if (spec.mode==='stack') {
    const bars = spec.series.filter(s=>s.kind==='column');
    for (let i=0;i<spec.labels.length;i++) {
      values.push(bars.reduce((sum,s)=>sum+Math.max(0,s.values[i]),0),
                  bars.reduce((sum,s)=>sum+Math.min(0,s.values[i]),0));
    }
  }
  const min=Math.min(...values), max=Math.max(...values);
  const span=(max-min)/6||1, base=10**Math.floor(Math.log10(span));
  const step=[1,2,2.5,5,10].map(x=>x*base).find(x=>x>=span-1e-12);
  const left=Math.floor(min/step+1e-12);
  const right=Math.max(left+1,Math.ceil(max/step-1e-12));
  let digits=Math.max(0,-Math.floor(Math.log10(step)));
  if (Math.abs(step*10**digits-Math.round(step*10**digits))>1e-9) digits++;
  return {min:left*step,max:right*step,step,digits,ticks:Array.from({length:right-left+1},(_,i)=>(left+i)*step)};
}

function dualAxisRanges(spec) {
  const ranges=[false,true].map(right=>axisRange({...spec,mode:'line',
    series:spec.series.filter(series=>(series.kind==='column')===right)}));
  const pos=Math.max(...ranges.map(axis=>Math.round(axis.max/axis.step)));
  const neg=Math.max(...ranges.map(axis=>Math.round(-axis.min/axis.step)));
  return ranges.map(axis=>({...axis,min:-neg*axis.step,max:pos*axis.step,
    ticks:Array.from({length:pos+neg+1},(_,i)=>(i-neg)*axis.step)}));
}

function chooseTicks(length, step) {
  const result=[];
  for(let i=0;i<length;i+=step) result.push(i);
  const last=length-1;
  if (result.at(-1)!==last) {
    if (last-result.at(-1)<Math.max(2,step-1)) result.pop();
    result.push(last);
  }
  return result;
}

function visibleSpec(spec, compact) {
  if (!compact) return spec;
  const start=spec.labels.findIndex(x=>x>='2026Q1');
  const labels=spec.labels.slice(start);
  return {...spec,labels,states:spec.states.slice(start),ai_estimates:spec.ai_estimates.slice(start),
    status_notes:spec.status_notes.slice(start),ticks:chooseTicks(labels.length,4),
    series:spec.series.map(s=>({...s,values:s.values.slice(start)})),
    band:spec.band?{...spec.band,low:spec.band.low.slice(start),high:spec.band.high.slice(start)}:null};
}

function makeSVG(base, compact=false, measure='both') {
  const visible=visibleSpec(base,compact);
  const spec=measure==='both'?visible:{...visible,
    series:visible.series.filter(s=>s.key.includes(`_${measure}_`))};
  const frame=document.getElementById(base.id).querySelector('figure');
  frame.replaceChildren();
  const svg=element(frame,'svg',{xmlns:namespace,viewBox:'0 0 600 400',role:'img',
    'aria-label':spec.title,'data-report-chart':''});
  const text=(x,y,content,role='label',anchor='start',color)=>
    element(svg,'text',{x,y,'data-chart-role':role,'text-anchor':anchor,...(color?{style:`fill:${color};stroke:#fff;stroke-width:4px;stroke-linejoin:round;paint-order:stroke fill`}:{})},content);
  const line=(x1,y1,x2,y2,role,attrs={})=>
    element(svg,'line',{x1,y1,x2,y2,'data-chart-role':role,...attrs});
  element(svg,'rect',{width:600,height:400,fill:'#FFFFFF'});
  text(300,23,spec.title,'title','middle');

  const capexQuarterly=spec.id==='G15b';
  const dualResponse=spec.mode==='dual_response';
  const responseDashes=['8 4','none','9 4 2 4'];
  if(capexQuarterly) text(300,46,'图例：2027全年AI实际投资增速','legend','middle');
  const legend=[
    ...(spec.scopeCaption?[{label:spec.scopeCaption,kind:'scope',color:'#B8BEC6'}]:[]),
    ...spec.series.filter(series=>!['hidden','mirror'].includes(series.kind)),
    ...(spec.band?[{...spec.band,kind:'band'}]:[]),
    ...(spec.id==='G01'?[{label:'即时估计及预测',kind:'dash',color:'#003296'}]:[]),
  ];
  const legendRows=[];
  for(const item of legend) {
    const width=31+ctxMeasure.measureText(item.label).width+13;
    let row=legendRows.at(-1);
    if(!row || row.width+width>568) {
      row={width:0,items:[]};
      legendRows.push(row);
    }
    row.items.push({item,width});
    row.width+=width;
  }
  legendRows.forEach((row,index)=>{
    let cursor=(600-row.width+13)/2;
    const y=(capexQuarterly?66:45)+22*index;
    for(const {item:s,width} of row.items) {
      if (s.kind==='column'||s.kind==='band') {
        element(svg,'rect',{x:cursor,y:y-4,width:19,height:9,fill:s.color});
      } else if (s.kind==='point') {
        if(s.key==='NYNowcast') {
          element(svg,'rect',{x:cursor+5.5,y:y-3,width:7,height:7,fill:s.color,
            transform:`rotate(45 ${cursor+9} ${y+.5})`});
        } else {
          element(svg,'circle',{cx:cursor+9,cy:y+.5,r:3.5,fill:s.color});
        }
      } else {
        line(cursor,y,cursor+20,y,'legend',{stroke:s.color,'stroke-width':2.8,
          'stroke-dasharray':dualResponse?responseDashes[spec.series.indexOf(s)]:(s.kind==='dash'?'7 4':'none')});
      }
      text(cursor+25,y+5,s.label,'legend');
      cursor+=width;
    }
  });
  const dual=spec.mode==='dual';
  const [scale,scaleRight]=dualResponse?spec.y_scales.map(axis=>({
    ...axis,digits:0,ticks:Array.from({length:1+(axis.max-axis.min)/axis.step},(_,i)=>axis.min+i*axis.step),
  })):dual?dualAxisRanges(spec):[axisRange(spec),null];
  const tickLabels=scale.ticks.map(t=>t.toFixed(scale.digits));
  const maxTick=Math.max(...tickLabels.map(x=>ctxMeasure.measureText(x).width));
  const unitWidth=ctxMeasure.measureText(spec.unit).width;
  const wealthTimeline=spec.id.startsWith('G12');
  const left=wealthTimeline?83:dual?62:Math.max(12+maxTick,9+unitWidth/2+maxTick/2);
  const response=spec.mode==='response'||dualResponse;
  const top=(capexQuarterly?114:dualResponse?94:dual?110:90)+22*Math.max(0,legendRows.length-1), bottom=response?341:capexQuarterly?346:367;
  const endpoint=spec.series.some(s=>s.kind==='point'&&s.values.at(-1)!==null);
  const right=dual||dualResponse?540:spec.id==='G13c'?589:endpoint?593:596;
  const padded=spec.mode==='stack'||dual;
  const gap=(right-left)/Math.max(1,padded?spec.labels.length:spec.labels.length-1);
  const pressure=response?spec.labels.map(Number):[];
  const [pxMin,pxMax,xStep,xName]=response?(spec.numeric_domain||[
    Math.min(-20,20*Math.floor(Math.min(...pressure)/20)),20*Math.ceil(Math.max(...pressure)/20),
    20,'AI实际投资增速（%）']):[0,0,0,''];
  const xValue=value=>left+(value-pxMin)/(pxMax-pxMin)*(right-left);
  const xAt=i=>response?xValue(pressure[i]):left+(i+(padded?.5:0))*gap;
  const yAt=y=>bottom-(y-scale.min)*(bottom-top)/(scale.max-scale.min);
  const yAtRight=y=>bottom-(y-scaleRight.min)*(bottom-top)/(scaleRight.max-scaleRight.min);
  const startLabels={'nowcast':'即时估计','forecast':'预测'};
  if (spec.band) {
    let group=[];
    const emit=()=>{
      if (!group.length) return;
      const upper=group.map(i=>`${xAt(i)},${yAt(spec.band.high[i])}`);
      const lower=[...group].reverse().map(i=>`${xAt(i)},${yAt(spec.band.low[i])}`);
      element(svg,'polygon',{points:[...upper,...lower].join(' '),fill:spec.band.color,'data-series':'interval'});
      group=[];
    };
    spec.labels.forEach((_,i)=>{
      if (spec.band.low[i]===null||spec.band.high[i]===null) emit();
      else group.push(i);
    });
    emit();
  }

  spec.states.forEach((phase,i)=>{
    if (i===0 || phase===spec.states[i-1] || !startLabels[phase]) return;
    const boundary=xAt(i);
    line(boundary,top,boundary,bottom,'forecast-boundary',{stroke:'#5B9BD5',
      'stroke-width':1.35,'stroke-dasharray':phase==='forecast'?'3 4':'1.2 4'});
    if (['G03','G01','G07c'].includes(spec.id)||wealthTimeline||dual) {
      const tag=`${spec.labels[i]}${startLabels[phase]}`;
      const start=phase==='forecast', width=ctxMeasure.measureText(tag).width;
      const x=start?Math.min(596-width,boundary+4):Math.max(4+width,boundary-4);
      text(x,top-9,tag,'boundary-label',start?'start':'end');
    }
  });
  if (spec.id==='G15a') {
    const x=xAt(spec.labels.length-1);
    line(x,top,x,bottom,'capex-baseline',{stroke:'#B8BEC6','stroke-width':1.2,'stroke-dasharray':'4 4'});
    text(x-5,top-8,`基准 ${pressure.at(-1).toFixed(1)}%`,'boundary-label','end');
  }
  if (capexQuarterly) {
    text(300,395,'2026Q4为共同即时估计起点','unit','middle');
    const x=xAt(spec.labels.indexOf('2028Q1'));
    line(x,top,x,bottom,'capex-handoff',{stroke:'#5B9BD5','stroke-width':1,'stroke-dasharray':'4 4'});
    text(x+5,top-8,'2028起维持相对投资缺口','boundary-label');
  }
  if (spec.id==='G10a' && scale.min < 2 && scale.max > 2) {
    line(left,yAt(2),right,yAt(2),'threshold',{stroke:'#9E0000','stroke-width':1,'stroke-dasharray':'3 4'});
  }
  if(scale.min<0 && scale.max>0) line(left,yAt(0),right,yAt(0),'zero',{stroke:'#B8BEC6','stroke-width':1});
  if(dual||dualResponse) {
    line(right,top,right,bottom,'axis');
    text(595,top-(dualResponse?16:31),spec.secondary_unit,'unit','end');
    for(const value of scaleRight.ticks) {
      const yp=yAtRight(value);
      line(right,yp,right+5,yp,'tick');
      text(right+9,yp+4.9,value.toFixed(scaleRight.digits),'tick-label');
    }
  }
  line(left,bottom,right,bottom,'axis');
  line(left,top,left,bottom,'axis');
  text(Math.max(4+unitWidth/2,left-9-maxTick/2),top-(dual?31:16),spec.unit,'unit','middle');
  scale.ticks.forEach((value,i)=>{
    const curve=yAt(value);
    line(left-5,curve,left,curve,'tick');
    text(left-9,curve+4.9,tickLabels[i],'tick-label','end');
  });
  if(response) {
    for(let value=pxMin;value<=pxMax;value+=xStep) {
      const x=xValue(value);
      line(x,bottom,x,bottom+5,'tick');
      const label=String(value), half=ctxMeasure.measureText(label).width/2;
      text(Math.min(595-half,Math.max(4+half,x)),bottom+22,label,'tick-label','middle');
    }
    text((left+right)/2,394,xName,'unit','middle');
  } else {
    for(const i of spec.ticks) {
      const period=spec.labels[i];
      const label=period.includes('Q')?(period.endsWith('Q1')?period.slice(0,4):period.slice(2)):period;
      const x=xAt(i), half=ctxMeasure.measureText(label).width/2;
      line(x,bottom,x,bottom+5,'tick');
      text(Math.min(596-half,Math.max(4+half,x)),capexQuarterly?369:spec.labels[0].includes('Q')?393:396,label,'tick-label','middle');
    }
  }
  const plus=spec.labels.map(()=>0), minus=spec.labels.map(()=>0);
  for(const [seriesIndex,s] of spec.series.entries()) {
    const useRight=dualResponse&&seriesIndex>0;
    const lineAxis=useRight?yAtRight:yAt;
    if(s.kind==='column') {
      s.values.forEach((v,i)=>{
        if(v===null||v===0) return;
        const side=v>0?plus:minus, axis=dual?yAtRight:yAt, before=axis(side[i]);
        side[i]+=v;
        const after=axis(side[i]);
        element(svg,'rect',{x:xAt(i)-gap*.34,y:Math.min(after,before),width:gap*.68,height:Math.abs(after-before),
          fill:s.color,'fill-opacity':spec.states[i]==='actual'||spec.saturated_columns?1:.62,'data-series':s.key,
          'data-axis':dual?'right':'left'});
      });
      continue;
    }
    if(s.kind==='point') {
      s.values.forEach((v,i)=>{
        if(v===null) return;
        if(s.key==='NYNowcast') {
          element(svg,'rect',{x:xAt(i)-3.5,y:yAt(v)-3.5,width:7,height:7,fill:s.color,
            transform:`rotate(45 ${xAt(i)} ${yAt(v)})`,'data-series':s.key});
        } else {
          element(svg,'circle',{cx:xAt(i),cy:yAt(v),r:4,fill:s.color,'data-series':s.key});
        }
        if(s.key==='base_turn') {
          const callout=`${spec.labels[i]} ${v.toFixed(1)}`;
          const half=ctxMeasure.measureText(callout).width/2;
          const x=Math.max(4+half,Math.min(596-half,xAt(i)));
          const y=Math.max(top+3,yAt(v)-11);
          text(x,y,callout,'turn-label','middle');
        }
      });
      continue;
    }
    let currentPath=null;
    const paths=[];
    for(let i=1;i<s.values.length;i++) {
      if(s.values[i]===null||s.values[i-1]===null) {
        currentPath=null;
        continue;
      }
      const dash=['forecast','nowcast'].includes(spec.states[i]);
      const stop=`${xAt(i).toFixed(2)},${lineAxis(s.values[i]).toFixed(2)}`;
      if(!currentPath||currentPath.dash!==dash) {
        const start=`${xAt(i-1).toFixed(2)},${lineAxis(s.values[i-1]).toFixed(2)}`;
        currentPath={dash,d:[`M${start}`]};
        paths.push(currentPath);
      }
      currentPath.d.push(`L${stop}`);
    }
    for(const path of paths) element(svg,'path',{d:path.d.join(' '),fill:'none',stroke:s.color,
      'stroke-width':2.8,'stroke-dasharray':dualResponse?responseDashes[seriesIndex]:(path.dash?'8 4':'none'),
      'stroke-linejoin':'round','data-series':s.key,'data-axis':useRight?'right':'left'});
    if (response) s.values.forEach((v,i)=>{
      if (v!==null) element(svg,'circle',{cx:xAt(i),cy:lineAxis(v),r:dualResponse?2.5:3.5,
        fill:s.color,'data-series':s.key,'data-axis':useRight?'right':'left'});
    });
    if (spec.id==='G03b' && s.key==='gdp_calendar_pct') {
      spec.labels.forEach((label,i)=>{
        if (!['2027','2028','2029'].includes(label) || s.values[i]===null) return;
        text(xAt(i),Math.max(top+12,yAt(s.values[i])-8),`${s.values[i].toFixed(2)}%`,'point-label','middle');
        const ai=spec.annotation_ai_totals[i];
        if(ai!==null) text(xAt(i),yAt(ai)-6,`AI ${ai.toFixed(2)}`,'point-label','middle');
      });
    }
  }
  if(dual) {
    const selected=spec.labels.indexOf(base.selectedQuarter||'2026Q3');
    if(selected>=0) {
      const xp=xAt(selected);
      const priceSeries=spec.series.find(s=>s.kind==='line'), gdpSeries=spec.series.find(s=>s.kind==='column');
      const returning=priceSeries.values[selected], impact=gdpSeries.values[selected];
      const sign=(value,digits)=>`${value>0?'+':''}${value.toFixed(digits)}`;
      line(xp,top,xp,bottom,'selected-quarter',{stroke:'#5B9BD5','stroke-width':1,'stroke-dasharray':'2 4'});
      if(returning!==null) element(svg,'circle',{cx:xp,cy:yAt(returning),r:4,
        fill:priceSeries.color,stroke:'#FFFFFF','stroke-width':1.1,'data-selected-period':spec.labels[selected]});
      if(impact!==null) element(svg,'circle',{cx:xp,cy:yAtRight(impact),r:4,
        fill:gdpSeries.color,stroke:'#FFFFFF','stroke-width':1.1,'data-selected-period':spec.labels[selected]});
      if(returning!==null) {
        const label=`股价 ${sign(returning,1)}%`,w=ctxMeasure.measureText(label).width;
        text(Math.max(4,Math.min(595-w,xp+6)),Math.max(top+15,yAt(returning)-8),label,'point-label','start',priceSeries.color);
      }
      if(impact!==null) {
        const label=`GDP贡献 ${sign(impact,3)} pp`,w=ctxMeasure.measureText(label).width;
        text(Math.min(595,Math.max(w+4,xp-7)),Math.min(bottom-6,yAtRight(impact)+17),label,'point-label','end',gdpSeries.color);
      }
    }
  }
  if(dualResponse) {
    const selected=pressure.indexOf(Number(base.selectedUSShock??10));
    if(selected>=0) {
      const xp=xAt(selected), preferLeft=xp>(left+right)/2;
      const names=['财富','2027','2028'];
      const points=spec.series.map((series,i)=>({
        series,i,value:series.values[selected],yp:(i?yAtRight:yAt)(series.values[selected]),
      })).filter(point=>point.value!==null).sort((a,b)=>a.yp-b.yp);
      line(xp,top,xp,bottom,'selected-shock',{stroke:'#5B9BD5','stroke-width':1,'stroke-dasharray':'2 4'});
      points.forEach(({series,i,yp})=>{
        element(svg,'circle',{cx:xp,cy:yp,r:6-i,fill:i===0?'#fff':series.color,stroke:series.color,
          'stroke-width':i===0?2.5:1.4,'data-selected-us-shock':pressure[selected]});
      });
      let previous=top-9;
      points.forEach(({series,i,value,yp},index)=>{
        const labelY=Math.min(bottom-6-21*(points.length-index-1),Math.max(previous+21,yp+5));
        previous=labelY;
        if(Math.abs(labelY-5-yp)>8) line(xp,yp,xp+(preferLeft?-9:9),labelY-5,'selected-leader',
          {stroke:series.color,'stroke-width':1});
        text(xp+(preferLeft?-11:11),labelY,`${names[i]} ${displayNumber(value,2,true)}`,
          'point-label',preferLeft?'end':'start',series.color).dataset.usResponseLabel=series.label;
      });
    }
  }
  if(spec.id==='G13c') {
    const selected=spec.labels.indexOf(String(base.selectedShock??10));
    if(selected>=0) {
      const xp=xAt(selected);
      line(xp,top,xp,bottom,'selected-shock',{stroke:'#5B9BD5','stroke-width':1,'stroke-dasharray':'2 4'});
      spec.series.forEach((series,i)=>{
        const v=series.values[selected];
        if(v===null) return;
        const yp=yAt(v);
        element(svg,'circle',{cx:xp,cy:yp,r:6,fill:'#fff',stroke:series.color,
            'stroke-width':2.7,'data-selected-shock':spec.labels[selected]});
        const preferLeft=xp>(left+right)/2;
        const label=`${series.label} ${displayNumber(v,4,true)} pp`;
        text(xp+(preferLeft?-10:10),Math.min(bottom-5,Math.max(top+11,yp+(i===0?14:-11))),
             label,'point-label',preferLeft?'end':'start',series.color).dataset.responseLabel=series.label;
      });
    }
  }
  if (spec.id==='G15a') {
    const selected=pressure.indexOf(Number(base.selectedCapex ?? 50));
    const x=xAt(selected);
    const toLeft=x>(left+right)/2;
    line(x,top,x,bottom,'capex-selected',{stroke:'#5B9BD5','stroke-width':1,'stroke-dasharray':'2 4'});
    spec.series.forEach(series=>{
      const v=series.values[selected], y=yAt(v);
      element(svg,'circle',{cx:x,cy:y,r:5.8,fill:'#fff',stroke:series.color,'stroke-width':2.5,
          'data-capex-selected':pressure[selected]});
      text(x+(toLeft?-9:9),Math.max(top+15,y-9),`${series.label} ${v.toFixed(3)}%`,
           'point-label',toLeft?'end':'start',series.color).dataset.capexLabel=series.label;
    });
  }
  for(let i=0;i<spec.labels.length;i++) {
    const from=response&&i>0?(xAt(i-1)+xAt(i))/2:Math.max(left,xAt(i)-gap/2);
    const to=response&&i+1<spec.labels.length?(xAt(i)+xAt(i+1))/2:Math.min(right,xAt(i)+gap/2);
    const column=element(svg,'rect',{x:from,y:top,width:to-from,
      height:bottom-top,fill:'transparent','aria-hidden':'true'});
    const phase=spec.states[i];
    const state=spec.status_notes[i] || (phase==='actual' && spec.ai_estimates[i] ? '历史AI研究估计' :
      {'actual':'已公布','nowcast':'即时估计','forecast':'预测','conditional':'条件规格'}[phase]);
    const values=spec.series.map(s=>s.values[i]===null?'':`${s.label} ${s.values[i].toFixed(2)}`).filter(Boolean);
    element(column,'title',{},[`${spec.labels[i]} ${state}`,...values].join(' · '));
  }
}

for (const figure of payload.figures) {
  makeSVG(figure);
  if (figure.measures) {
    const measure=document.getElementById(figure.id).querySelector('[data-measure]');
    measure.onchange=()=>makeSVG(figure,false,measure.value);
  }
  if (figure.zoom) {
    const button=document.getElementById(figure.id).querySelector('[data-focus]');
    button.onclick=()=>{
      const zoom=button.getAttribute('aria-pressed')==='false';
      makeSVG(figure,zoom);
      button.setAttribute('aria-pressed',String(zoom));
      button.textContent=zoom?'显示 2022-2029':'聚焦 2026-2029';
    };
  }
}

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
    const scope=document.getElementById('response-scope');
    const previous=scope.value;
    const responseCard=document.getElementById('G13c');
    try {
      scope.value=previous==='ai_basket'?'all_listed':'ai_basket';
      updateWealthResponse();
      files.push({name:`G13c ${scopeNames[scope.value]} · 股价响应.png`,
        data:new Uint8Array(await (await render(responseCard)).arrayBuffer())});
    } finally {
      scope.value=previous;
      updateWealthResponse();
    }
    save(storedZip(files),'美国GDP预测图集.zip');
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

document.getElementById('csv').onclick=()=>{
  save(new Blob(['\uFEFF',payload.quarterly],{type:'text/csv;charset=utf-8'}),'美国季度实际GDP预测_季度数据.csv');
  status.textContent='季度数据已生成';
};

document.getElementById('ai-csv').onclick=()=>{
  const files=Object.entries(payload.ai_downloads).map(([name,content])=>({
    name,
    data:encoder.encode('﻿'+content),
  }));
  save(storedZip(files),'美国GDP预测_AI数据.zip');
  status.textContent='AI数据压缩包已生成';
};

for (const bridge of document.querySelectorAll('[data-bridge]')) {
  const selector=bridge.querySelector('[data-bridge-select]');
  selector.onchange=()=>{
    for (const panel of bridge.querySelectorAll('[data-bridge-period]')) {
      panel.hidden=panel.dataset.bridgePeriod!==selector.value;
    }
  };
}

function updatePressureTable() {
  const year=document.getElementById('stress-year').value;
  const metric=document.getElementById('stress-metric');
  const wrapper=document.getElementById('stress-matrix');
  const data=payload.stress_grid.filter(row=>row.year===year);
  const growths=[...new Set(data.map(row=>Number(row.ai_investment_growth_2027_pct)))].sort((a,b)=>b-a);
  const changes=[0,10,20,30];
  const div=document.createElement('div'), table=document.createElement('table');
  div.className='summary';
  const caption=table.createCaption();
  caption.textContent=`${year}年 ${metric.selectedOptions[0].textContent}`;
  const head=table.createTHead().insertRow();
  for (const label of ['2027年AI实际投资增速',...changes.map(share=>`篮子回撤${share}%`)]) {
    const th=document.createElement('th');
    th.scope='col';th.textContent=label;head.append(th);
  }
  const body=table.createTBody();
  for (const growth of growths) {
    const tr=body.insertRow(), th=document.createElement('th');
    th.scope='row';th.textContent=`${growth.toFixed(2)}%`;tr.append(th);
    for (const decline of changes) {
      const row=data.find(row=>Number(row.ai_investment_growth_2027_pct)===growth
        && Number(row.stock_drop_pct)===decline);
      const td=tr.insertCell();
      const value=row && row[metric.value]!=='' ? Number(row[metric.value]) : null;
      td.textContent=value===null?'缺测':value.toFixed(metric.value==='cumulative_real_output_diff_bn'?2:3);
      if (value!==null && metric.value==='gdp_calendar_pct' && value<2) td.dataset.under='true';
    }
  }
  div.append(table);
  wrapper.replaceChildren(div);
}
for (const selector of ['stress-year','stress-metric']) {
  document.getElementById(selector).onchange=updatePressureTable;
}
updatePressureTable();

function displayNumber(raw, digits=2, signed=false) {
  if (raw===null || raw===undefined || raw==='') return '缺测';
  const amount=Number(raw);
  return Number.isFinite(amount)?`${signed&&amount>0?'+':''}${amount.toFixed(digits)}`:'缺测';
}

function readoutTable(container, title, columns, rows) {
  const wrap=document.createElement('div'), table=document.createElement('table');
  wrap.className='summary';
  table.createCaption().textContent=title;
  const header=table.createTHead().insertRow();
  for(const column of columns) {
    const th=document.createElement('th');
    th.scope='col';th.textContent=column;header.append(th);
  }
  const body=table.createTBody();
  for(const row of rows) {
    const tr=body.insertRow();
    const heading=document.createElement('th');
    heading.scope='row';heading.textContent=row[0];tr.append(heading);
    for(const value of row.slice(1)) tr.insertCell().textContent=value;
  }
  wrap.append(table);
  container.append(wrap);
}

function readoutCards(container, items) {
  const cards=document.createElement('dl');
  cards.className='readout-cards';
  for(const [label,value] of items) {
    const group=document.createElement('div');
    group.append(document.createElement('dt'),document.createElement('dd'));
    group.firstChild.textContent=label;
    group.lastChild.textContent=value;
    cards.append(group);
  }
  container.append(cards);
}
const responseAI=payload.figures.find(figure=>figure.id==='G13c').series;
const scopeNames={ai_basket:'AI8篮子',all_listed:'美国居民全部上市股票（含海外）'};

function updateHistoricalWealth() {
  const scope=document.getElementById('history-scope').value;
  const quarter=document.getElementById('history-period').value;
  const target=document.getElementById('history-readout');
  const row=payload.wealth_history.find(item=>item.scope===scope&&item.quarter===quarter);
  target.replaceChildren();
  if (!row) { target.textContent='缺测'; return; }
  const phase={actual:'历史行情与研究估计',nowcast:'即时估计',forecast:'预测'}[row.status]||row.status;
  readoutCards(target,[
    [scopeNames[scope]+' · '+phase, quarter],
    ['股价涨幅', displayNumber(row.price_return_pct,2,true)+'%'],
    ['居民持仓价格重估', displayNumber(row.price_mark_nominal_bn,2,true)+' 名义十亿美元'],
    ['消费支持 · 扣进口前 / 后', [row.pce_gross_real_saar_bn,row.pce_domestic_real_saar_bn].map(value=>displayNumber(value)).join(' / ')+' 实际十亿美元·折年'],
    ['GDP贡献 · 含前期传导', displayNumber(row.gdp_contribution_pp,3,true)+' pp'],
  ]);
  const details=document.createElement('details');
  details.append(document.createElement('summary'));
  details.firstChild.textContent='完整历史核算表';
  target.append(details);
  readoutTable(details,`${quarter} · ${phase}`,[
    '范围','本季价格变动（%）','期初持仓（名义十亿美元）','价格重估（名义十亿美元）',
    '模型重估输入（名义十亿美元）','消费毛支持（实际十亿美元·折年）',
    '扣进口后（实际十亿美元·折年）','GDP贡献（百分点·环比折年）',
  ],[[
    row.scope==='all_listed'?'美国居民持有的全部上市股票（含海外）':row.price_scope_label,
    displayNumber(row.price_return_pct,2,true),displayNumber(row.resident_holdings_nominal_bn),
    displayNumber(row.price_mark_nominal_bn,2,true),displayNumber(row.valuation_gain_nominal_bn,2,true),
    displayNumber(row.pce_gross_real_saar_bn,2,true),displayNumber(row.pce_domestic_real_saar_bn,2,true),
    displayNumber(row.gdp_contribution_pp,3,true),
  ]]);
  for(const id of ['G13a','G13b']) {
    const spec=payload.figures.find(figure=>figure.id===id);
    spec.selectedQuarter=quarter;
    makeSVG(spec);
  }
}

function updateWealthResponse() {
  const choice=document.getElementById('response-shock').value;
  const target=document.getElementById('response-readout');
  const scope=document.getElementById('response-scope').value;
  const rows=payload.wealth_response.filter(row=>row.scope===scope&&Number(row.price_shock_pct)===Number(choice));
  target.replaceChildren();
  if (!rows.length) { target.textContent='缺测'; return; }
  const example=rows[0];
  readoutCards(target,[
    [scopeNames[scope]+' · '+displayNumber(choice,0,true)+'%',
      displayNumber(example.shock_wealth_change_nominal_bn/1000,3,true)+' 万亿美元名义财富'],
    ...rows.map(row=>[
      row.year+' 兑现 · 消费扣进口前 / 后',
      displayNumber(row.wealth_pce_gross_change_bn,2,true)+' / '+displayNumber(row.wealth_pce_domestic_change_bn,2,true)+' 实际十亿美元',
    ]),
    ...rows.map(row=>[
      row.year+' GDP增速变化',
      displayNumber(row.gdp_growth_change_pp,4,true)+' pp',
    ]),
  ]);
  const details=document.createElement('details');
  details.append(document.createElement('summary'));
  details.firstChild.textContent='持仓和全年核算明细';
  target.append(details);
  const context=document.createElement('p');
  context.textContent=`冲击前基准季末居民持仓 ${displayNumber(example.base_shock_quarter_end_holdings_nominal_bn)} 名义十亿美元。重估折实际为 ${displayNumber(example.shock_wealth_change_real_bn,2,true)} 十亿美元（2017年价）。`;
  details.append(context);
  readoutTable(details,'相对B的全年实际变化',[
    '兑现年度','消费毛额（十亿美元）','扣进口后（十亿美元）','GDP水平差（十亿美元）','GDP增速差（百分点）',
  ],rows.map(row=>[
    row.year,displayNumber(row.wealth_pce_gross_change_bn,2,true),displayNumber(row.wealth_pce_domestic_change_bn,2,true),
    displayNumber(row.gdp_level_change_bn,2,true),displayNumber(row.gdp_growth_change_pp,4,true),
  ]));
  const spec=payload.figures.find(figure=>figure.id==='G13c');
  spec.title='股价额外涨跌对全年GDP增速的影响';
  spec.series=(scope==='ai_basket'?responseAI:payload.all_response_chart.series).map(series=>({
    ...series,label:series.label}));
  spec.scopeCaption=scopeNames[scope];
  spec.selectedShock=choice;
  makeSVG(spec);
}

for(const id of ['history-scope','history-period']) document.getElementById(id).onchange=updateHistoricalWealth;
for(const id of ['response-shock','response-scope']) document.getElementById(id).onchange=updateWealthResponse;
updateHistoricalWealth();
updateWealthResponse();

function updateCapex() {
  const value=document.getElementById('capex-growth').value;
  const row=payload.capex_annual.find(r=>r.ai_growth_2027_pct===value);
  const target=document.getElementById('capex-readout');
  target.replaceChildren();
  readoutCards(target,[
    ['2027年AI实际投资增速',displayNumber(value)+'%'],
    ['2027年AI实际投资额',displayNumber(row.ai_real_2027_bn)+' 十亿美元（2017年价）'],
    ...['2027','2028'].map(year=>[
      year+'年美国GDP增速 · 相对基准差值',
      displayNumber(row['gdp_'+year],3)+'% · '+displayNumber(row['diff_'+year],6,true)+' pp',
    ]),
  ]);
  const spec=payload.figures.find(figure=>figure.id==='G15a');
  spec.selectedCapex=value;
  makeSVG(spec);
}

document.getElementById('capex-growth').onchange=updateCapex;
for (const button of document.querySelectorAll('[data-capex-csv]')) {
  button.onclick=()=>{
    const file=button.dataset.capexCsv;
    save(new Blob(['\ufeff',payload.ai_downloads[file]],{type:'text/csv;charset=utf-8'}),file);
  };
}
updateCapex();


function updateUSWealthResponse() {
  const choice=Number(document.getElementById('us-wealth-shock').value);
  const target=document.getElementById('us-wealth-readout');
  const row=payload.us_wealth.find(item=>Number(item.price_shock_pct)===choice);
  const spec=payload.figures.find(figure=>figure.id==='G13e');
  target.replaceChildren();
  if (!row) { target.textContent='缺测'; return; }
  const amount=value=>displayNumber(value,2,true);
  readoutCards(target,[
    ['美股额外涨跌',displayNumber(choice,0,true)+'%'],
    ['2027Q1居民名义财富存量差',amount(row.wealth_trillion)+' 万亿美元'],
    ...[2027,2028].flatMap(year=>[
      [year+'全年实际消费 · 含进口',amount(row['pce_'+year])+' 十亿美元（2017年价）'],
      [year+'全年实际消费中的国内部分',amount(row['domestic_'+year])+' 十亿美元（2017年价）'],
    ]),
  ]);
  spec.selectedUSShock=choice;
  makeSVG(spec);
}

const usWealthChoice=document.getElementById('us-wealth-shock');
if (usWealthChoice) {
  usWealthChoice.onchange=updateUSWealthResponse;
  updateUSWealthResponse();
}
