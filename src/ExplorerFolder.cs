using System;
using System.Runtime.InteropServices;
using System.Windows;
using System.Windows.Interop;

// Use the Windows Common Item Dialog, including Explorer's address bar and UNC navigation.
internal static class ExplorerFolder {
    [ComImport, Guid("D57C7288-D4AD-4768-BE02-9D969532D960"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IFileOpenDialog {
        [PreserveSig] int Show(IntPtr owner);
        void SetFileTypes(uint count,IntPtr filters);
        void SetFileTypeIndex(uint index);
        void GetFileTypeIndex(out uint index);
        void Advise(IntPtr events,out uint cookie);
        void Unadvise(uint cookie);
        void SetOptions(uint flags);
        void GetOptions(out uint flags);
        void SetDefaultFolder(IShellItem folder);
        void SetFolder(IShellItem folder);
        void GetFolder(out IShellItem folder);
        void GetCurrentSelection(out IShellItem item);
        void SetFileName([MarshalAs(UnmanagedType.LPWStr)]string name);
        void GetFileName(out IntPtr name);
        void SetTitle([MarshalAs(UnmanagedType.LPWStr)]string title);
        void SetOkButtonLabel([MarshalAs(UnmanagedType.LPWStr)]string text);
        void SetFileNameLabel([MarshalAs(UnmanagedType.LPWStr)]string text);
        void GetResult(out IShellItem item);
    }
    [ComImport, Guid("43826D1E-E718-42EE-BC55-A1E261C37BFE"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IShellItem {
        void BindToHandler(IntPtr context,ref Guid handler,ref Guid id,out IntPtr result);
        void GetParent(out IShellItem parent);
        void GetDisplayName(uint type,out IntPtr name);
    }
    internal static string Pick(Window owner,string title){
        const uint PickFolders=0x20, ForceFileSystem=0x40, PathMustExist=0x800, NoChangeDir=8;
        var type=Type.GetTypeFromCLSID(new Guid("DC1C5A9C-E88A-4DDE-A5A1-60F82A20AEF7"));
        var dialog=(IFileOpenDialog)Activator.CreateInstance(type);
        IShellItem result=null;
        IntPtr path=IntPtr.Zero;
        try {
            uint flags;
            dialog.GetOptions(out flags);
            dialog.SetOptions(flags|PickFolders|ForceFileSystem|PathMustExist|NoChangeDir);
            dialog.SetTitle(title);
            int hr=dialog.Show(owner==null?IntPtr.Zero:new WindowInteropHelper(owner).Handle);
            if(hr==unchecked((int)0x800704C7))return null;
            Marshal.ThrowExceptionForHR(hr);
            dialog.GetResult(out result);
            result.GetDisplayName(0x80058000,out path); // SIGDN_FILESYSPATH
            return Marshal.PtrToStringUni(path);
        } finally {
            if(path!=IntPtr.Zero)Marshal.FreeCoTaskMem(path);
            if(result!=null)Marshal.ReleaseComObject(result);
            Marshal.ReleaseComObject(dialog);
        }
    }
}
