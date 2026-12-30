using System;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Text;
using System.Collections.Generic;
using System.Security.Cryptography;
using System.Web.Script.Serialization;

// Run on a private copy of a previous build. The fetch delegate serves local fixtures.
public class UpdateFlow{
 static void Assert(bool ok,string name){if(!ok)throw new Exception(name);}
 static void Refuses(Action fn,string test){
   try{fn();}catch(TargetInvocationException ex){Console.WriteLine("Rejected "+test+" "+ex.InnerException.GetType().Name);return;}
   throw new Exception("Unexpected acceptance: "+test);
 }
 static int Main(string[] args){
   try{Run(args);return 0;}catch(Exception e){Console.WriteLine(e);return 1;}
 }
 static void Run(string[] args){
   var type=Assembly.Load(File.ReadAllBytes(args[0])).GetType("UpdateCore");
   Assert(type!=null,"Update checking unavailable");
   string root=args[1],feed=args[2];
   var check=type.GetMethod("Check");var prepare=type.GetMethod("Prepare");var install=type.GetMethod("Install");
   Func<Uri,int,byte[]> fetch=(uri,n)=>{
     var path=Path.Combine(feed,uri.AbsolutePath.TrimStart('/'));
     var data=File.ReadAllBytes(path);
     Assert(data.Length<=n,"size");
     return data;
   };
   var prefs=Path.Combine(root,"data","models.json");
   var model=Path.Combine(root,"translate","private.gguf");
   var sources=Path.Combine(root,"model-sources.json");
   Directory.CreateDirectory(Path.GetDirectoryName(prefs));Directory.CreateDirectory(Path.GetDirectoryName(model));
   foreach(var p in new[]{prefs,model,sources})File.WriteAllText(p,"keep");
   var plan=check.Invoke(null,new object[]{root,fetch});
   Assert(plan!=null,"never reported newer release");
   var requests=new List<string>();
   Func<Uri,int,byte[]> corrupt=(uri,n)=>new byte[]{1,2,3};
   Refuses(()=>prepare.Invoke(null,new object[]{root,plan,corrupt,null}),"invalid download");
   Func<Uri,int,byte[]> tamper=(uri,n)=>{
     var data=fetch(uri,n);
     var text=Encoding.UTF8.GetString(data);var ix=text.IndexOf("signature",StringComparison.Ordinal)+12;
     data[ix]=(byte)(data[ix]==65?66:65);
     return data;
   };
   Refuses(()=>check.Invoke(null,new object[]{root,tamper}),"tampered metadata");
   Func<Uri,int,byte[]> recorder=(uri,n)=>{requests.Add(uri.LocalPath);return fetch(uri,n);};
   string stage=(string)prepare.Invoke(null,new object[]{root,plan,recorder,null});
   Assert(requests.Count==2,"expected only changed engine and exe: "+requests.Count);
   var old=Path.Combine(root,"app","engine.py");var before=File.ReadAllBytes(old);
   var exe=Path.Combine(root,"SubTale.exe");
   using(var handle=File.Open(exe,FileMode.Open,FileAccess.Read,FileShare.Read)){
      Refuses(()=>install.Invoke(null,new object[]{root,stage}),"locked application");
   }
   Assert(File.ReadAllBytes(old).SequenceEqual(before),"rollback did not restore original engine");
   stage=(string)prepare.Invoke(null,new object[]{root,plan,fetch,null});
   install.Invoke(null,new object[]{root,stage});
   Assert(check.Invoke(null,new object[]{root,fetch})==null,"duplicate offer");
   Assert(File.ReadAllBytes(exe).SequenceEqual(File.ReadAllBytes(args[0])),"wrong EXE");
   Assert(!File.ReadAllBytes(old).SequenceEqual(before),"engine unchanged");
   foreach(var p in new[]{prefs,model,sources})Assert(File.ReadAllText(p)=="keep","settings changed");
   var local=type.GetMethod("LocalUpgrade");
   string setup=Path.GetDirectoryName(args[0]);
   File.Delete(Path.Combine(root,"app","channel.json"));
   local.Invoke(null,new object[]{setup,root});
   Assert(File.Exists(Path.Combine(root,"app","channel.json")),"cannot enable configured channel for existing same build");
   Assert(File.ReadAllText(prefs)=="keep","local upgrade changed settings");
   Console.WriteLine("OK signed manifest, two changed files only, rollback, local data and repeat check");
 }
}
