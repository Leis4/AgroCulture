from pathlib import Path
import subprocess as s
p=Path(__file__).parent
b=(p/'FiduceAgro.html').read_bytes();(p/'embedded.h').write_text('static const unsigned char app_data[]={'+','.join(map(str,b))+'};')
for lib,funcs in {'kernel32':['GetEnvironmentVariableW','CreateDirectoryW','CreateFileW','WriteFile','CloseHandle','ExitProcess'],'shell32':['ShellExecuteW'],'user32':['MessageBoxW']}.items():
 (p/f'{lib}.def').write_text('LIBRARY '+lib+'.dll\nEXPORTS\n'+'\n'.join(funcs)+'\n');s.run(['lld-link','/lib',f'/def:{lib}.def','/machine:x64',f'/out:{lib}.lib'],cwd=p,check=True)
s.run(['clang++','--target=x86_64-pc-windows-msvc','-ffreestanding','-fno-exceptions','-fno-rtti','-fno-stack-protector','-O2','-c','launcher.cpp','-o','launcher.obj'],cwd=p,check=True)
s.run(['lld-link','/subsystem:windows','/entry:start','/nodefaultlib','/machine:x64','/out:FiduceAgro.exe','launcher.obj','kernel32.lib','shell32.lib','user32.lib'],cwd=p,check=True)
