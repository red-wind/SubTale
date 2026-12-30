using System;
using System.IO;
using System.Linq;
using System.Text;
using System.Net;
using System.Reflection;
using System.Collections.Generic;
using System.Security.Cryptography;
using System.Web.Script.Serialization;

// Shared by the desktop client, the detached installer and the release builder.
// Only application files in this list belong to the channel. No executable path
// or post-install command is supplied by a server.
public static class UpdateCore {
    public static readonly string[] Managed={
        "app/portable.py","app/compat.py","app/deploy.py","app/engine.py","app/i18n.py","app/modelhub.py",
        "app/accuracy.py","app/checkpoint.py","app/subtitles.py","app/sources.py","app/voices.py",
        "app/recognize.py","app/story.py","app/breaks.py","app/proof.py","app/catalog.json","app/recommendations.json","app/languages.json",
        "Guide.txt","使用说明.txt","LICENSE","THIRD_PARTY.md","SubTale.exe"
    };
    public class Channel { public string feed,key; }
    public class Entry { public string path,hash; public int size; }
    public class Release { public string product,version,runtime,notes; public Entry[] files; }
    public class Envelope { public string body,signature; }
    public class Plan {
        public Release release;
        public Entry[] changes;
        public bool full;
        internal byte[] signed;
    }
    public const string Product="SubTale-win-x64-1";
    public const int MaxManifest=65536;
    static string Text(byte[] data){return Encoding.UTF8.GetString(data).TrimStart('\uFEFF');}
    public static string Hash(byte[] data){
        using(var sha=SHA256.Create())return BitConverter.ToString(sha.ComputeHash(data)).Replace("-","").ToLowerInvariant();
    }
    public static string Digest(string file){return Hash(File.ReadAllBytes(file));}
    public static string Runtime(string dir){
        return Digest(Path.Combine(dir,"app/assets.json"))+"-"+Digest(Path.Combine(dir,"python/python314.dll"));
    }
    static string Safe(string dir,string relative){
        string file=Path.Combine(dir,relative);
        var first=relative.Split('/')[0];
        foreach(var item in new[]{Path.Combine(dir,first),file})
            if((File.Exists(item)||Directory.Exists(item))&&(File.GetAttributes(item)&FileAttributes.ReparsePoint)!=0)
                throw new InvalidDataException("Linked update path");
        return file;
    }
    // The distribution always uses SubTale.exe. Existing 0.7/0.8 installations
    // keep their original executable name so their shortcuts continue to work.
    public static string Launcher(string dir){
        var file=Safe(dir,"SubTale.exe");
        if(File.Exists(file))return file;
        var old=Safe(dir,"SubKit.exe");
        return File.Exists(old)?old:file;
    }
    static string Destination(string dir,string name){
        return name=="SubTale.exe"?Launcher(dir):Safe(dir,name);
    }
    static bool Portable(string dir){
        return File.Exists(Path.Combine(dir,"app/portable.py"))&&File.Exists(Path.Combine(dir,"python/python.exe"))&&File.Exists(Path.Combine(dir,"SubTale.exe"));
    }
    public static bool Configured(string dir){
        return File.Exists(Path.Combine(dir,"app/channel.json"))&&(Portable(dir)||File.Exists(Path.Combine(dir,".subkit")));
    }
    static void Installed(string dir){
        if(!Portable(dir)&&File.ReadAllText(Path.Combine(dir,".subkit")).Trim()!="subkit-user-01")throw new InvalidDataException("Installation");
    }
    static Channel Load(string dir){
        Installed(dir);
        var site=new JavaScriptSerializer().Deserialize<Channel>(File.ReadAllText(Safe(dir,"app/channel.json")));
        var uri=new Uri(site.feed);
        if(uri.Scheme!="https"||uri.UserInfo!=""||uri.Fragment!="")throw new InvalidDataException("HTTPS");
        return site;
    }
    public static byte[] Fetch(Uri address,int limit){
        if(address.Scheme!="https"||address.UserInfo!="")throw new InvalidDataException("HTTPS");
        for(int attempt=0;attempt<4;attempt++){
            var request=(HttpWebRequest)WebRequest.Create(address);
            request.AllowAutoRedirect=false;
            request.Timeout=15000;request.ReadWriteTimeout=20000;
            request.UserAgent="SubTale-Updater";
            request.CachePolicy=new System.Net.Cache.RequestCachePolicy(System.Net.Cache.RequestCacheLevel.NoCacheNoStore);
            using(var response=(HttpWebResponse)request.GetResponse()){
                if((int)response.StatusCode>=300&&(int)response.StatusCode<400){
                    address=new Uri(address,response.Headers["Location"]);
                    if(address.Scheme!="https"||address.UserInfo!="")throw new InvalidDataException("HTTPS");
                    continue;
                }
                if(response.StatusCode!=HttpStatusCode.OK||response.ContentLength>limit)throw new InvalidDataException("Response");
                using(var input=response.GetResponseStream())
                using(var output=new MemoryStream()){
                    byte[] buf=new byte[65536];
                    int n;
                    while((n=input.Read(buf,0,buf.Length))>0){
                        if(output.Length+n>limit)throw new InvalidDataException("Size");
                        output.Write(buf,0,n);
                    }
                    return output.ToArray();
                }
            }
        }
        throw new InvalidDataException("Redirect");
    }
    static Plan Read(string dir,Channel site,byte[] raw){
        if(raw.Length>MaxManifest)throw new InvalidDataException("Manifest");
        var js=new JavaScriptSerializer();
        var doc=js.Deserialize<Envelope>(Text(raw));
        byte[] body=Convert.FromBase64String(doc.body);
        using(var rsa=new RSACryptoServiceProvider(new CspParameters(24))){
            rsa.PersistKeyInCsp=false;
            rsa.FromXmlString(site.key);
            if(!rsa.PublicOnly||rsa.KeySize<2048||!rsa.VerifyData(body,"SHA256",Convert.FromBase64String(doc.signature)))
                throw new InvalidDataException("Signature");
        }
        var release=js.Deserialize<Release>(Text(body));
        if(release.product!=Product||release.files==null||release.files.Length!=Managed.Length||
           !release.files.Select(f=>f.path).SequenceEqual(Managed)||release.files.Any(f=>f.size<=0||f.size>8388608||
              f.hash==null||f.hash.Length!=64||!f.hash.All(c=>"0123456789abcdef".Contains(c)))||
           release.files.Sum(f=>(long)f.size)>33554432)throw new InvalidDataException("Inventory");
        var old=AssemblyName.GetAssemblyName(Launcher(dir)).Version;
        var next=new Version(release.version);
        if(next<=old)return null;
        var plan=new Plan{release=release,signed=raw,full=release.runtime!=Runtime(dir)};
        plan.changes=release.files.Where(f=>!Matches(Destination(dir,f.path),f)).ToArray();
        if(!plan.changes.Any(f=>f.path=="SubTale.exe"))throw new InvalidDataException("Version");
        return plan;
    }
    static bool Matches(string path,Entry f){
        return File.Exists(path)&&new FileInfo(path).Length==f.size&&Digest(path)==f.hash;
    }
    public static Plan Check(string dir,Func<Uri,int,byte[]> fetch){
        var site=Load(dir);
        return Read(dir,site,fetch(new Uri(site.feed),MaxManifest));
    }
    static string Stage(string dir,string id){
        Guid value;
        if(!Guid.TryParseExact(id,"N",out value))throw new InvalidDataException("Update id");
        return Safe(dir,".update-"+id);
    }
    public static string Prepare(string dir,Plan plan,Func<Uri,int,byte[]> fetch,Action<int,int> progress){
        var site=Load(dir);
        var verified=Read(dir,site,plan.signed);
        if(verified==null||verified.full)throw new InvalidOperationException("Full setup required");
        string id=Guid.NewGuid().ToString("N"),stage=Stage(dir,id);
        Directory.CreateDirectory(stage);
        int done=0,total=verified.changes.Sum(e=>e.size);
        try{
            foreach(var entry in verified.changes){
                var bytes=fetch(new Uri(new Uri(site.feed),"files/"+entry.hash+".bin"),entry.size);
                if(bytes.Length!=entry.size||Hash(bytes)!=entry.hash)throw new InvalidDataException("Checksum");
                File.WriteAllBytes(Path.Combine(stage,entry.hash),bytes);
                done+=entry.size;
                if(progress!=null)progress(done,total);
            }
            File.WriteAllBytes(Path.Combine(stage,"latest.json"),verified.signed);
            return id;
        }catch{ClearStage(stage,verified.changes);throw;}
    }
    static void ClearStage(string stage,Entry[] entries){
        try{
            foreach(var e in entries)File.Delete(Path.Combine(stage,e.hash));
            File.Delete(Path.Combine(stage,"latest.json"));
            Directory.Delete(stage,false);
        }catch(IOException){}catch(UnauthorizedAccessException){}
    }
    public static void Install(string dir,string id){
        string stage=Stage(dir,id);
        var plan=Read(dir,Load(dir),File.ReadAllBytes(Safe(stage,"latest.json")));
        if(plan==null||plan.full)throw new InvalidOperationException("Full setup required");
        foreach(var entry in plan.changes)
            if(!Matches(Safe(stage,entry.hash),entry))throw new InvalidDataException("Staged file");
        Replace(dir,plan.changes,e=>Safe(stage,e.hash),plan.release.version);
        ClearStage(stage,plan.changes);
    }
    public static void LocalUpgrade(string source,string dir){
        Installed(dir);
        var version=AssemblyName.GetAssemblyName(Safe(source,"SubTale.exe")).Version;
        var installed=AssemblyName.GetAssemblyName(Launcher(dir)).Version;
        if(version<installed||Runtime(dir)!=Runtime(source))
            throw new InvalidOperationException("Extract the full portable package");
        if(version==installed){
            // A maintainer can enable notifications after distributing an offline build.
            // An existing trust anchor is never replaced at the same version.
            if(!File.Exists(Safe(source,"app/channel.json"))||File.Exists(Safe(dir,"app/channel.json"))||
                Digest(Safe(source,"SubTale.exe"))!=Digest(Launcher(dir)))
                throw new InvalidOperationException("No newer version");
            File.Copy(Safe(source,"app/channel.json"),Safe(dir,"app/channel.json"),false);
            return;
        }
        var files=Managed.Concat(new[]{"app/UpdateHost.exe"}).ToList();
        if(File.Exists(Path.Combine(source,"app/channel.json")))files.Add("app/channel.json");
        var changed=files.Select(name=>Describe(source,name)).Where(f=>!Matches(Destination(dir,f.path),f)).ToArray();
        Replace(dir,changed,e=>Safe(source,e.path),version.ToString());
    }
    public static Entry Describe(string dir,string name){
        var path=Safe(dir,name);
        return new Entry{path=name,size=checked((int)new FileInfo(path).Length),hash=Digest(path)};
    }
    static void Replace(string dir,Entry[] entries,Func<Entry,string> input,string version){
        using(var guard=new FileStream(Safe(dir,".update.lock"),FileMode.OpenOrCreate,FileAccess.ReadWrite,FileShare.None)){
            if(new Version(version)<=AssemblyName.GetAssemblyName(Launcher(dir)).Version)throw new InvalidOperationException("Already installed");
            var previous=Path.Combine(dir,".previous-"+Guid.NewGuid().ToString("N"));
            Directory.CreateDirectory(previous);
            var completed=new Stack<Action>();
            try{
                int i=0;
                foreach(var e in entries.OrderBy(e=>e.path=="SubTale.exe"?1:0)){
                    var dest=Destination(dir,e.path);
                    string backup=Path.Combine(previous, (++i).ToString());
                    string incoming=backup+".new";
                    File.Copy(input(e),incoming,false);
                    if(!Matches(incoming,e))throw new InvalidDataException("Integrity");
                    if(e.path=="SubTale.exe"&&AssemblyName.GetAssemblyName(incoming).Version.ToString()!=version)
                        throw new InvalidDataException("File version");
                    if(File.Exists(dest)){
                        File.Replace(incoming,dest,backup);
                        completed.Push(delegate{File.Replace(backup,dest,null);});
                    }else{
                        File.Move(incoming,dest);
                        completed.Push(delegate{File.Move(dest,incoming);});
                    }
                }
            }catch{
                while(completed.Count>0)completed.Pop()();
                throw;
            }
            // Clean only named backups from this transaction after the last replace.
            try{
                for(int j=1;j<=entries.Length;j++)File.Delete(Path.Combine(previous,j.ToString()));
                Directory.Delete(previous,false);
            }catch(IOException){}catch(UnauthorizedAccessException){}
        }
    }
}
