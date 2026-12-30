// Build a multi-resolution Windows icon directly from the app's vector mark.
using System;
using System.IO;
using System.Linq;
using System.Xml;
using System.Windows;
using System.Windows.Markup;
using System.Windows.Media;
using System.Windows.Media.Imaging;

class BuildIcon {
    static byte[] Draw(string xaml,int size){
        var elem=(FrameworkElement)XamlReader.Parse(xaml);
        elem.Margin=new Thickness(0);
        elem.Measure(new Size(36,36));
        elem.Arrange(new Rect(0,0,36,36));elem.UpdateLayout();
        var bmp=new RenderTargetBitmap(size,size,size*96.0/36,size*96.0/36,PixelFormats.Pbgra32);
        bmp.Render(elem);
        var image=new PngBitmapEncoder();image.Frames.Add(BitmapFrame.Create(bmp));
        using(var stream=new MemoryStream()){image.Save(stream);return stream.ToArray();}
    }
    [STAThread] static void Main(string[] args){
        var doc=new XmlDocument();doc.Load(args[0]);
        string xaml=doc.SelectSingleNode("//*[@Name='Mark']").OuterXml;
        var sizes=new[]{16,20,24,32,40,48,64,128,256};
        var frames=sizes.Select(s=>Draw(xaml,s)).ToArray();
        using(var output=new BinaryWriter(File.Create(args[1]))){
            output.Write((ushort)0);output.Write((ushort)1);output.Write((ushort)sizes.Length);
            int offset=6+16*sizes.Length;
            for(int i=0;i<sizes.Length;i++){
                output.Write((byte)sizes[i]);output.Write((byte)sizes[i]);output.Write((ushort)0);
                output.Write((ushort)1);output.Write((ushort)32);
                output.Write(frames[i].Length);output.Write(offset);offset+=frames[i].Length;
            }
            foreach(var frame in frames)output.Write(frame);
        }
    }
}
