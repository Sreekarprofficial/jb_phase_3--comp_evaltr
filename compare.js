function compare(){
 const rows=data.cases
 $('compare').hidden=rows.length<2
 if(rows.length<2)return
 const options=rows.map((x,i)=>'<option value="'+i+'">'+esc(x.key+' · '+x.status+' · '+x.id.slice(0,5))+'</option>').join('')
 for(let id of ['one','two']){$(id).innerHTML=options;$(id).onchange=diff}
 $('two').value='1'
 diff()
}
function diff(){
 const a=data.cases[$('one').value],b=data.cases[$('two').value]
 const fields=x=>[x.message,money(x.amount),x.purchased,...stages.slice(0,5).map(s=>x.events.find(e=>e.agent===s)?.detail||'—'),x.reason,x.status,money(x.refund)]
 const left=fields(a),right=fields(b)
 $('diff').innerHTML=['Message','Amount','Date',...stages.slice(0,5),'Reason','Outcome','Refund'].map((name,i)=>{
 let changed=left[i]!==right[i]
 return '<div class="pair '+(changed?'changed':'')+'"><b>'+name+(changed?' •':'')+'</b><span>'+esc(left[i])+'</span><span>'+esc(right[i])+'</span></div>'
 }).join('')
}
