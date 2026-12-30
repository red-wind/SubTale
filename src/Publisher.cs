using System;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Text;
using System.Security.Cryptography;
using System.Web.Script.Serialization;

// Publisher-only utility. Nothing is sent over the network.
public static class Publisher {
    static void Save(string path,string content){File.WriteAllText(path,content,new UTF8Encoding(false));}
    static int Main(string[] args){
        try{
            if(args.Length!=5)throw new ArgumentException("setup.zip output-dir feed-url signing-key notes");
            string zip=args[0],output=args[1],address=args[2],privatePath=Path.GetFullPath(args[3]);
            var uri=new Uri(address);
            if(uri.Scheme!="https"||uri.UserInfo!=""||uri.Query!=""||uri.Fragment!=""||!uri.AbsolutePath.EndsWith("/latest.json"))
                throw new ArgumentException("Use a public HTTPS address ending in /latest.json");
            if(privatePath.StartsWith(Path.GetFullPath(output).TrimEnd('\\')+"\\",StringComparison.OrdinalIgnoreCase))
                throw new ArgumentException("Keep signing keys outside the distribution folder.");
            if(Directory.Exists(output)&&Directory.EnumerateFileSystemEntries(output).Any())throw new IOException("Use a new release folder");
            Directory.CreateDirectory(output);
            var js=new JavaScriptSerializer();
            string working=Path.Combine(output,"build");
            ZipFile.ExtractToDirectory(zip,working);
            string root=Path.Combine(working,"SubTale");
            string feed=Path.Combine(output,"feed");
            Directory.CreateDirectory(Path.Combine(feed,"files"));
            using(var rsa=new RSACryptoServiceProvider(3072,new CspParameters(24))){
                rsa.PersistKeyInCsp=false;
                if(File.Exists(privatePath)){
                    var key=ProtectedData.Unprotect(File.ReadAllBytes(privatePath),null,DataProtectionScope.CurrentUser);
                    rsa.ImportCspBlob(key);
                }else{
                    Directory.CreateDirectory(Path.GetDirectoryName(privatePath));
                    var key=ProtectedData.Protect(rsa.ExportCspBlob(true),null,DataProtectionScope.CurrentUser);
                    using(var fs=new FileStream(privatePath,FileMode.CreateNew,FileAccess.Write))fs.Write(key,0,key.Length);
                    Console.WriteLine("A new signing key was protected for this Windows account. Keep it private.");
                }
                string version=System.Reflection.AssemblyName.GetAssemblyName(Path.Combine(root,"SubTale.exe")).Version.ToString();
                var entries=UpdateCore.Managed.Select(file=>UpdateCore.Describe(root,file)).ToArray();
                var release=new UpdateCore.Release{product=UpdateCore.Product,version=version,runtime=UpdateCore.Runtime(root),notes=args[4],files=entries};
                var body=Encoding.UTF8.GetBytes(js.Serialize(release));
                var env=new UpdateCore.Envelope{body=Convert.ToBase64String(body),signature=Convert.ToBase64String(rsa.SignData(body,"SHA256"))};
                string manifest=js.Serialize(env);
                if(Encoding.UTF8.GetByteCount(manifest)>UpdateCore.MaxManifest)throw new InvalidDataException("Shorten release notes");
                foreach(var entry in entries){
                    string path=Path.Combine(feed,"files",entry.hash+".bin");
                    if(!File.Exists(path))File.Copy(Path.Combine(root,entry.path),path);
                }
                Save(Path.Combine(feed,"latest.json"),manifest);
                var channel=new UpdateCore.Channel{feed=address,key=rsa.ToXmlString(false)};
                Save(Path.Combine(root,"app/channel.json"),js.Serialize(channel));
                var name="SubTale-"+version+"-Setup.zip";
                var result=Path.Combine(output,name);
                ZipFile.CreateFromDirectory(working,result);
                Save(Path.Combine(output,name+".sha256"),UpdateCore.Digest(result)+"  "+name+"\n");
                Console.WriteLine("Prepared "+version+" in "+Path.GetFullPath(output));
            }
            return 0;
        }catch(Exception e){Console.Error.WriteLine(e.Message);return 1;}
    }
}
