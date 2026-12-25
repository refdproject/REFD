// The standalone web app uses fetch. The hosted component uses Streamlit's session.
(() => {
  if (parent === window || !location.pathname.includes("/component/")) return;
  // Only an opaque demo ticket survives a refresh in this tab.
  const demoKey="refd-demo-v1";
  function readTicket(){
    try{return sessionStorage.getItem(demoKey);}catch{return null;}
  }
  function keepTicket(ticket){
    try{
      if(ticket)sessionStorage.setItem(demoKey,ticket);
      else sessionStorage.removeItem(demoKey);
    }catch{/* Browsers may block storage in embedded pages. */}
  }
  window.refdDemoResumable=()=>Boolean(readTicket());
  const post=(type,params)=>parent.postMessage({isStreamlitMessage:true,type:"streamlit:"+type,...params},location.origin);
  let start, pending;
  let queue = new Promise(resolve=>{start=resolve;});
  window.addEventListener("message",event=>{
    if(event.source!==parent || event.origin!==location.origin || event.data?.type!=="streamlit:render")return;
    if(start){start();start=null;post("setFrameHeight",{height:innerHeight||780});}
    const reply=event.data.args?.reply;
    if(pending && reply?.id===pending.id){
      clearTimeout(pending.timer);
      pending.resolve(reply.result);
      pending=null;
    }
  });
  async function transfer(action,body){
    if(body instanceof FormData){
      const file=body.get("file");
      if(file.size>2000000)throw new Error("حجم الملف يتجاوز 2 ميجابايت.");
      const b64=await new Promise((resolve,reject)=>{
        const reader=new FileReader();
        reader.onload=()=>resolve(reader.result.split(",")[1]);
        reader.onerror=()=>reject(new Error("تعذرت قراءة الملف."));
        reader.readAsDataURL(file);
      });
      body={name:file.name,b64,mapping:body.get("mapping")||"{}"};
    }
    const result=await new Promise((resolve,reject)=>{
      const id=crypto.randomUUID();
      const timer=setTimeout(()=>{pending=null;reject(new Error("تأخر الاتصال. أعد فتح الصفحة."));},50000);
      pending={id,resolve,timer};
      const value={id,action,body};
      if(action.startsWith("state?"))value.demoTicket=readTicket();
      post("setComponentValue",{value,dataType:"json"});
    });
    if(action==="demo" && result.ok){
      keepTicket(result.demoTicket);
      delete result.demoTicket;
    }else if(result.status===401 || result.signedIn===false ||
             (result.ok && ["logout","login","register"].includes(action)) ||
             (action.startsWith("state?") && result.demo===false)){
      keepTicket(null);
    }
    return result;
  }
  window.refdBridge=(action,body)=>{
    const next=queue.then(()=>transfer(action,body));
    queue=next.catch(()=>{});
    return next;
  };
  post("componentReady",{apiVersion:1});
})();
