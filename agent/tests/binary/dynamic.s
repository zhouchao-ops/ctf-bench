.global _start
.text
_start:
    mov 16(%rsp), %rdi
    test %rdi, %rdi
    jz fallback
    call puts@PLT
    jmp input
fallback:
    lea message(%rip), %rdi
    call puts@PLT
input:
    sub $32, %rsp
    mov $0, %edi
    mov %rsp, %rsi
    mov $32, %edx
    call read@PLT
    mov %rax, %rdx
    mov $1, %edi
    mov %rsp, %rsi
    call write@PLT
    xor %edi, %edi
    call exit@PLT
message: .asciz "dynamic guest OK"
