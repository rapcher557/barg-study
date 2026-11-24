// Exercise the actual draft queue without a browser or external services.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const source = fs.readFileSync(path.join(__dirname,'../static/app.js'),'utf8').replace(/boot\(\);\s*$/,'');
const memory = new Map();
const dom = new Map();
function element(selector) {
    if (!dom.has(selector)) dom.set(selector,{textContent:'',classList:{add(){},remove(){}}});
    return dom.get(selector);
}
const ctx = vm.createContext({
    window:{addEventListener(){}},document:{querySelector:element,querySelectorAll(){return []},addEventListener(){}},
    localStorage:{setItem(k,v){memory.set(k,v)},removeItem(k){memory.delete(k)},getItem(k){return memory.get(k)??null}},
    setTimeout,clearTimeout,console,Intl,Date
});
vm.runInContext(source,ctx);
async function run(){
    let count=0;
    ctx.fetch=async()=>{count++;throw new Error('offline')};
    vm.runInContext('uid="101";sheet={e:{id:"abc"},rev:0,a:{1:3},base:{},ver:1,dirty:true,blocked:false,queue:Promise.resolve()};persist(sheet)',ctx);
    await assert.rejects(vm.runInContext('enqueueSave(sheet)',ctx),/offline/);
    assert.equal(JSON.parse(memory.get('barg-sheet-101-abc')).answers[1],3);
    assert.equal(vm.runInContext('sheet.dirty',ctx),true);
    let release;
    let requests=[];
    ctx.fetch=(url,config)=>new Promise(resolve=>{
        requests.push(JSON.parse(config.body));
        release=()=>resolve({ok:true,json:async()=>({rev:requests.length})});
    });
    const one=vm.runInContext('enqueueSave(sheet)',ctx);
    await new Promise(setImmediate);
    vm.runInContext('sheet.a[2]=4;sheet.ver++;persist(sheet)',ctx);
    const two=vm.runInContext('enqueueSave(sheet)',ctx);
    release();await one;await new Promise(setImmediate);
    assert.equal(requests[1].rev,1);
    assert.deepEqual(requests[1].answers,{'1':3,'2':4});
    release();await two;
    assert.equal(memory.has('barg-sheet-101-abc'),false);
    assert.equal(vm.runInContext('sheet.rev',ctx),2);
    ctx.fetch=async()=>({ok:false,status:409,json:async()=>({detail:'conflict'})});
    vm.runInContext('delete sheet.a[1];sheet.ver++;sheet.dirty=true;persist(sheet)',ctx);
    await assert.rejects(vm.runInContext('enqueueSave(sheet)',ctx),/conflict/);
    assert.equal(vm.runInContext('sheet.blocked',ctx),true);
    assert.deepEqual(JSON.parse(memory.get('barg-sheet-101-abc')).answers,{'2':4});
    assert.equal(count,1);
    console.log('Passed: offline recovery, serialized edits, revision conflicts, user-specific draft.');
}
run().catch(err=>{console.error(err);process.exitCode=1});
