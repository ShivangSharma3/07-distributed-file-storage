const el = id => document.getElementById(id);
let files = [], chunkSize, busy = false, paused = false, sharedId;
function bytes(size) {
  if (size < 1024) return size+' B';
  return size < 1048576 ? (size/1024).toFixed(1)+' KiB' : (size/1048576).toFixed(1)+' MiB';
}
async function api(url, method='GET', body) {
  const response = await fetch('/api/'+url,{method, body, cache:'no-store',
    headers:typeof body==='string'?{'Content-Type':'application/json'}:{}});
  if (response.status===204) return;
  const data=await response.json();
  if (!response.ok) throw Error(typeof data.detail==='string'?data.detail:'Check the file name and size.');
  return data;
}
function item(tag,text) {
  const node=document.createElement(tag);
  node.textContent=text;
  return node;
}
function button(text, handler) {
  const node=item('button',text);
  node.onclick=async()=>{
    node.disabled=true;
    try { await handler(); } catch(error) { el('notice').textContent=error.message; }
    finally {node.disabled=false;}
  };
  return node;
}
function draw() {
  const list=el('files');
  list.replaceChildren();
  for(const file of files.filter(f=>f.name.toLowerCase().includes(el('search').value.toLowerCase()))) {
    const row=item('div','');
    row.className='file';
    const title=item('div','');
    title.append(item('b',file.name),item('small',(file.version?'Version '+file.version:'Incomplete')+' · '+bytes(file.size)+' · '+file.chunks+' chunks'));
    const actions=item('div','');
    actions.className='actions';
    if(file.version) {
      const download=item('a','Download ↓');
      download.href='/api/files/'+file.id+'/download';
      actions.append(download,button('Share',()=>{
        sharedId=file.id;
        el('link').hidden=true;
        el('feedback').textContent='';
        el('share').textContent='Create link';
        el('dialog').showModal();
      }),button('Verify & repair',async()=>{
        el('notice').textContent='Verifying copies…';
        const result=await api('files/'+file.id+'/repair','POST');
        el('notice').textContent=file.name+' verified · '+result.repaired+' chunks repaired.';
      }));
    } else actions.append(button('Reselect file',()=>el('file').click()));
    row.append(title,actions);
    list.append(row);
  }
  el('empty').hidden=!!list.children.length;
  el('empty').textContent=files.length?'No matching files.':'Your uploaded files will appear here.';
}
async function refresh() {
  const data=await api('files');
  files=data.files;
  const published=files.filter(f=>f.version);
  el('count').textContent=published.length;
  el('size').textContent=bytes(published.reduce((sum,f)=>sum+f.size,0));
  el('unique').textContent=bytes(data.unique_bytes);
  draw();
}
async function nodes() {
  try {
    const pool=await api('nodes');
    el('online').textContent=pool.filter(n=>n.online).length+' / 3 online';
    el('nodes').replaceChildren();
    for(const node of pool) {
      const row=item('div','');
      row.className=node.online?'node':'node off';
      row.append(item('b','Node 0'+(node.id+1)),item('span',node.paused?'Paused':node.online?'Online':'Offline'),
        button(node.paused?'Resume':'Pause',async()=>{
          await api('nodes/'+node.id+'?paused='+!node.paused,'PUT');
          await nodes();
        }));
      el('nodes').append(row);
    }
  } catch { el('online').textContent='Disconnected'; }
}
async function upload(file) {
  if(!file || busy || !chunkSize) return;
  if(file.size>256*chunkSize) {el('upload').textContent='Choose a file up to 256 MiB.';return;}
  busy=true; paused=false;
  el('choose').disabled=true;
  el('pause').hidden=false;
  el('progress').hidden=false;
  el('progress').value=0;
  const hashes=[];
  const part=i=>file.slice(i*chunkSize,(i+1)*chunkSize);
  try {
    el('upload').textContent='Checking file…';
    for(let i=0;i*chunkSize<file.size;i++) {
      const buffer=await crypto.subtle.digest('SHA-256',await part(i).arrayBuffer());
      hashes.push(Array.from(new Uint8Array(buffer),b=>b.toString(16).padStart(2,'0')).join(''));
    }
    const job=await api('uploads','POST',JSON.stringify({name:file.name,size:file.size,hashes}));
    const sent=new Set();
    for(const i of job.missing) {
      if(paused) break;
      if(sent.has(hashes[i])) continue;
      el('upload').textContent='Uploading chunk '+(i+1)+' of '+hashes.length;
      await api('uploads/'+job.id+'/'+i,'PUT',part(i));
      sent.add(hashes[i]);
      el('progress').value=(i+1)/hashes.length;
    }
    if(paused) el('upload').textContent='Paused. Choose the same file again to continue.';
    else {
      const result=await api('uploads/'+job.id+'/complete','POST');
      el('progress').value=1;
      el('upload').textContent='Saved version '+result.version+' · '+sent.size+' new chunks transferred.';
    }
  } catch(error) { el('upload').textContent=error.message+' Reselect the file to retry.'; }
  finally {
    busy=false; el('choose').disabled=false; el('pause').hidden=true;
    el('file').value='';
    refresh().catch(error=>el('notice').textContent=error.message);
  }
}
el('choose').onclick=()=>el('file').click();
el('pause').onclick=()=>{paused=true;};
el('file').onchange=()=>upload(el('file').files[0]);
el('drop').ondragover=e=>{e.preventDefault();el('drop').classList.add('drag');};
el('drop').ondragleave=()=>el('drop').classList.remove('drag');
el('drop').ondrop=e=>{e.preventDefault();el('drop').classList.remove('drag');upload(e.dataTransfer.files[0]);};
el('search').oninput=draw;
el('close').onclick=()=>el('dialog').close();
el('ttl').onchange=()=>{el('link').hidden=true;el('share').textContent='Create link';el('feedback').textContent='';};
el('share').onclick=async()=>{
  try {
    if(el('link').hidden) {
      const result=await api('files/'+sharedId+'/share?seconds='+el('ttl').value,'POST');
      el('link').value=location.origin+result.path;
      el('link').hidden=false;
      el('share').textContent='Copy link';
    } else {
      await navigator.clipboard.writeText(el('link').value);
      el('feedback').textContent='Copied.';
    }
  } catch(error) { el('feedback').textContent=error.message; }
};
api('session').then(data=>{
  chunkSize=data.chunk_size;
  el('choose').disabled=false;
  return refresh();
}).catch(error=>el('upload').textContent=error.message);
nodes();
setInterval(()=>{if(!document.hidden) nodes();},4000);
