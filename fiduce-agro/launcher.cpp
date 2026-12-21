// Minimal x64 Windows launcher. Extracts embedded offline HTML and opens Edge app mode.
using DWORD=unsigned long;using BOOL=int;using HANDLE=void*;using HINSTANCE=void*;using HWND=void*;using WCHAR=wchar_t;
extern "C" {
__declspec(dllimport) DWORD __stdcall GetEnvironmentVariableW(const WCHAR*,WCHAR*,DWORD);
__declspec(dllimport) BOOL __stdcall CreateDirectoryW(const WCHAR*,void*);
__declspec(dllimport) HANDLE __stdcall CreateFileW(const WCHAR*,DWORD,DWORD,void*,DWORD,DWORD,HANDLE);
__declspec(dllimport) BOOL __stdcall WriteFile(HANDLE,const void*,DWORD,DWORD*,void*);
__declspec(dllimport) BOOL __stdcall CloseHandle(HANDLE);
__declspec(dllimport) void __stdcall ExitProcess(unsigned int);
__declspec(dllimport) HINSTANCE __stdcall ShellExecuteW(HWND,const WCHAR*,const WCHAR*,const WCHAR*,const WCHAR*,int);
__declspec(dllimport) int __stdcall MessageBoxW(HWND,const WCHAR*,const WCHAR*,unsigned int);
}
#include "embedded.h"
static WCHAR path[2048], args[4096];
static unsigned len(const WCHAR* p){unsigned n=0;while(p[n])++n;return n;}
static void append(WCHAR* p,const WCHAR* q){unsigned n=len(p);while(*q)p[n++]=*q++;p[n]=0;}
static void fail(const WCHAR* msg){MessageBoxW(0,msg,L"Fiduce Agro",0x10);ExitProcess(1);}
extern "C" void start(){DWORD n=GetEnvironmentVariableW(L"LOCALAPPDATA",path,1900);if(!n||n>=1900)fail(L"LOCALAPPDATA is unavailable.");append(path,L"\\FiduceAgro");CreateDirectoryW(path,0);append(path,L"\\FiduceAgro.html");HANDLE f=CreateFileW(path,0x40000000,1,0,2,0x80,0);if(f==(HANDLE)-1)fail(L"Cannot create application file.");DWORD written=0;BOOL ok=WriteFile(f,app_data,sizeof(app_data),&written,0);CloseHandle(f);if(!ok||written!=sizeof(app_data))fail(L"Cannot write application file.");append(args,L"--app=\"file:///");unsigned j=len(args);for(unsigned i=0;path[i];i++)args[j++]=path[i]==L'\\'?L'/':path[i];args[j]=0;append(args,L"\"");auto result=ShellExecuteW(0,L"open",L"msedge.exe",args,0,1);if((long long)result<=32){result=ShellExecuteW(0,L"open",path,0,0,1);if((long long)result<=32)fail(L"Install Microsoft Edge or a compatible browser.");}ExitProcess(0);}
