const CHARTS = %(charts)s, SERIES = %(series)s, INK2 = "%(ink2)s", RULE = "%(rule)s";
function fmt(v, f){ if(f==="percent") return Math.round(v*100)+"%%";
  if(f==="percent_change") return (v>=0?"+":"")+Math.round(v*100)+"%%"; return v.toLocaleString("en-US"); }
function option(c){
  const base = {animation:false, textStyle:{fontFamily:"-apple-system,Helvetica Neue,Arial"}, color:SERIES,
    tooltip:{trigger:"axis", valueFormatter:(v)=>fmt(v,c.format)},
    legend:c.series.length>1?{top:0,textStyle:{color:INK2}}:undefined,
    grid:{left:8,right:56,top:c.series.length>1?30:10,bottom:8,containLabel:true}};
  const val = {type:"value", splitLine:{lineStyle:{color:RULE}}, axisLabel:{color:INK2, formatter:(v)=>fmt(v,c.format)}};
  if(c.categories){
    const cats = [...c.categories].reverse();
    return Object.assign(base, {tooltip:{trigger:"axis",axisPointer:{type:"shadow"},valueFormatter:(v)=>fmt(v,c.format)},
      xAxis:val, yAxis:{type:"category", data:cats, axisLabel:{color:INK2}, axisTick:{show:false}, axisLine:{lineStyle:{color:RULE}}},
      legend:c.series.length>1?{top:0,textStyle:{color:INK2},data:c.series.map((s)=>s.name)}:undefined,
      series:c.series.map((s,k)=>({name:s.name, type:"bar", barGap:"20%%", barMaxWidth:16, k,
        itemStyle:{color:SERIES[k], borderRadius:[0,4,4,0]}, data:[...s.values].reverse(),
        label:{show:true, position:"right", color:INK2, fontSize:11, formatter:(p)=>fmt(p.value,c.format)}}))});
  }
  base.grid = Object.assign({}, base.grid, {left:16, right:52});
  return Object.assign(base, {xAxis:{type:"category", data:c.x, boundaryGap:c.x.length <= 3, axisLabel:{color:INK2, interval:0},
      axisLine:{lineStyle:{color:RULE}}}, yAxis:Object.assign({}, val, c.format==="percent"?{min:0}:{}),
    series:c.series.map((s)=>({name:s.name, type:"line", data:s.values, symbolSize:8, lineStyle:{width:2},
      labelLayout:{moveOverlap:"shiftY"},
      endLabel:{show:true, color:INK2, formatter:(p)=>fmt(p.value,c.format)}}))});  // names in the legend
}
if (window.echarts) {
  for (const el of document.querySelectorAll(".plot")) {
    const chart = echarts.init(el, null, {renderer:"svg"});
    chart.setOption(option(CHARTS[el.dataset.chart]));
    window.addEventListener("resize", () => chart.resize());
  }
} else {
  for (const el of document.querySelectorAll(".plot")) { el.style.height = "auto";
    el.textContent = "Interactive chart unavailable here; the data table below has the figures."; }
  for (const d of document.querySelectorAll("details")) d.open = true;
}
