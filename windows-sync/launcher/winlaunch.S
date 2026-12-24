/* Windows x64, Unicode path launcher. Uses only documented Windows APIs.
 * All references RIP-relative; import descriptors in RW/NX .data.
 */
.intel_syntax noprefix
.section .text
.global start, base, data_start, import_start, import_end, iat_start, iat_end
base:
start:
    sub rsp, 56
    xor ecx,ecx
    lea rdx,[rip+directory]
    mov r8d,32768
    call QWORD PTR [rip+iat_GetModuleFileNameW]
    test eax,eax
    jz error
    cmp eax,32768
    jae error
    mov ecx,eax
    lea rdx,[rip+directory]
find_slash:
    test ecx,ecx
    jz error
    dec ecx
    cmp WORD PTR [rdx+rcx*2],92
    jne find_slash
    mov WORD PTR [rdx+rcx*2+2],0
    lea rcx,[rip+exepath]
    lea rdx,[rip+directory]
    call QWORD PTR [rip+iat_lstrcpyW]
    lea rcx,[rip+exepath]
    lea rdx,[rip+exe_suffix]
    call QWORD PTR [rip+iat_lstrcatW]
    lea rcx,[rip+args]
    lea rdx,[rip+arg_prefix]
    call QWORD PTR [rip+iat_lstrcpyW]
    lea rcx,[rip+args]
    lea rdx,[rip+directory]
    call QWORD PTR [rip+iat_lstrcatW]
    lea rcx,[rip+args]
    lea rdx,[rip+arg_suffix]
    call QWORD PTR [rip+iat_lstrcatW]
    lea rcx,[rip+envbuf]
    lea rdx,[rip+directory]
    call QWORD PTR [rip+iat_lstrcpyW]
    lea rcx,[rip+envbuf]
    lea rdx,[rip+tcl_suffix]
    call QWORD PTR [rip+iat_lstrcatW]
    lea rcx,[rip+tcl_env]
    lea rdx,[rip+envbuf]
    call QWORD PTR [rip+iat_SetEnvironmentVariableW]
    lea rcx,[rip+envbuf]
    lea rdx,[rip+directory]
    call QWORD PTR [rip+iat_lstrcpyW]
    lea rcx,[rip+envbuf]
    lea rdx,[rip+tk_suffix]
    call QWORD PTR [rip+iat_lstrcatW]
    lea rcx,[rip+tk_env]
    lea rdx,[rip+envbuf]
    call QWORD PTR [rip+iat_SetEnvironmentVariableW]
    xor ecx,ecx
    lea rdx,[rip+open_verb]
    lea r8,[rip+exepath]
    lea r9,[rip+args]
    lea rax,[rip+directory]
    mov QWORD PTR [rsp+32],rax
    mov QWORD PTR [rsp+40],1
    call QWORD PTR [rip+iat_ShellExecuteW]
    cmp rax,32
    jbe error
    xor ecx,ecx
    call QWORD PTR [rip+iat_ExitProcess]
error:
    xor ecx,ecx
    lea rdx,[rip+error_text]
    lea r8,[rip+error_title]
    mov r9d,16
    call QWORD PTR [rip+iat_MessageBoxW]
    mov ecx,1
    call QWORD PTR [rip+iat_ExitProcess]
.balign 4096
data_start:
.macro rva x
.long \x-base+4096
.endm
.macro importdesc lookup,dll,iat
rva \lookup
.long 0,0
rva \dll
rva \iat
.endm
import_start:
importdesc ilt_kernel,kernel,iat_kernel
importdesc ilt_shell,shell,iat_shell
importdesc ilt_user,user,iat_user
.long 0,0,0,0,0
import_end:
.balign 8
.macro thunk label
.quad name_\label-base+4096
.endm
ilt_kernel:
thunk GetModuleFileNameW
thunk lstrcpyW
thunk lstrcatW
thunk SetEnvironmentVariableW
thunk ExitProcess
.quad 0
ilt_shell:
thunk ShellExecuteW
.quad 0
ilt_user:
thunk MessageBoxW
.quad 0
iat_start:
iat_kernel:
iat_GetModuleFileNameW: thunk GetModuleFileNameW
iat_lstrcpyW: thunk lstrcpyW
iat_lstrcatW: thunk lstrcatW
iat_SetEnvironmentVariableW: thunk SetEnvironmentVariableW
iat_ExitProcess: thunk ExitProcess
.quad 0
iat_shell:
iat_ShellExecuteW: thunk ShellExecuteW
.quad 0
iat_user:
iat_MessageBoxW: thunk MessageBoxW
.quad 0
iat_end:
.macro hintname n
.balign 2
name_\n: .short 0
.asciz "\n"
.endm
hintname GetModuleFileNameW
hintname lstrcpyW
hintname lstrcatW
hintname SetEnvironmentVariableW
hintname ExitProcess
hintname ShellExecuteW
hintname MessageBoxW
kernel: .asciz "KERNEL32.dll"
shell: .asciz "SHELL32.dll"
user: .asciz "USER32.dll"
.balign 2
exe_suffix: .short 114,117,110,116,105,109,101,92,112,121,116,104,111,110,119,46,101,120,101,0
.balign 2
arg_prefix: .short 45,88,32,117,116,102,56,32,34,0
.balign 2
arg_suffix: .short 114,117,110,116,105,109,101,92,98,111,111,116,115,116,114,97,112,46,112,121,34,0
.balign 2
tcl_suffix: .short 114,117,110,116,105,109,101,92,116,99,108,92,116,99,108,56,46,54,0
.balign 2
tk_suffix: .short 114,117,110,116,105,109,101,92,116,99,108,92,116,107,56,46,54,0
.balign 2
tcl_env: .short 84,67,76,95,76,73,66,82,65,82,89,0
.balign 2
tk_env: .short 84,75,95,76,73,66,82,65,82,89,0
.balign 2
open_verb: .short 111,112,101,110,0
.balign 2
error_text: .short 65,32,83,121,110,99,32,102,117,116,116,97,116,243,32,110,101,109,32,105,110,100,237,116,104,97,116,243,46,32,66,111,110,116,115,100,32,107,105,32,97,32,116,101,108,106,101,115,32,99,115,111,109,97,103,111,116,46,0
.balign 2
error_title: .short 79,77,83,73,32,84,111,111,108,115,32,83,121,110,99,32,48,46,51,46,48,0
.balign 2
directory: .zero 65536
.balign 2
exepath: .zero 66000
.balign 2
args: .zero 66000
.balign 2
envbuf: .zero 66000
