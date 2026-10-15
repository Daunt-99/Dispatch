/* Build checked-in, content-addressed assets. Terser is a build-only dependency. */
const fs=require('node:fs/promises'),path=require('node:path'),crypto=require('node:crypto');
const {minify}=require('terser');
async function build(){
 const root=path.join(__dirname,'../app/static'),out=path.join(root,'built');await fs.mkdir(out,{recursive:true});
 const manifest={};
 for(const name of ['app.js','route-utils.js','plan-utils.js','demo-utils.js','tools.js','library.js','driver.js','import-review.js','style.css','site.css']){
  let source=await fs.readFile(path.join(root,name),'utf8');
  if(name.endsWith('.js'))source=(await minify(source,{module:name==='tools.js',toplevel:name==='app.js',compress:true,mangle:true})).code;
  else source=source.replace(/\/\*[\s\S]*?\*\//g,'').replace(/\s+/g,' ').replace(/\s*([{};:,])\s*/g,'$1').trim();
  const ext=path.extname(name),hash=crypto.createHash('sha256').update(source).digest('hex').slice(0,12);
  const filename=`${name.slice(0,-ext.length)}.${hash}.min${ext}`;manifest[name]=filename;await fs.writeFile(path.join(out,filename),source);
 }
 const keep=new Set([...Object.values(manifest),'manifest.json']);for(const file of await fs.readdir(out))if(!keep.has(file))await fs.unlink(path.join(out,file));
 await fs.writeFile(path.join(out,'manifest.json'),JSON.stringify(manifest,null,2)+'\n');
}
build().catch(error=>{console.error(error);process.exitCode=1});
