	title	LOW: guarded program launch, crash capture, power control
;
; C-callable, small model, 8086 instructions only.
;
; While a child program runs, three interrupts are watched:
;   0  divide error      the program is ended, exit code 254
;   6  invalid opcode    the program is ended, exit code 254 (plain DOS hangs)
;   2  NMI               sent by the host to stop a hung program, exit code 253
; Registers, code bytes and stack are captured first.  A program can only be
; ended while DOS itself is not busy.  An NMI that arrives while DOS is busy
; sets a trap: the program is ended at its next DOS call.  A fault inside DOS cannot be
; survived: the record is marked and the machine waits for a reset.
;
_TEXT	segment word public 'CODE'
_TEXT	ends
_DATA	segment word public 'DATA'
_DATA	ends
DGROUP	group	_DATA
_TEXT	segment
	assume	cs:_TEXT,ds:DGROUP

	public	_gexec,_getcrash,_poweroff,_reboot,_ctlcoff,_halt

EXIT_CRASH equ	254
EXIT_KILL  equ	253

savss	dw	0
savsp	dw	0
active	db	0
indos	dd	0
old21	dd	0
armed	db	0

crash	label	byte			;struct crash in LOW.H
c_mark	db	'ACRASH'		;lets the host find it in memory
c_valid db	0			;1 = program ended, 2 = fault inside DOS
c_type	db	0
c_ax	dw	0
c_bx	dw	0
c_cx	dw	0
c_dx	dw	0
c_si	dw	0
c_di	dw	0
c_bp	dw	0
c_sp	dw	0
c_ds	dw	0
c_es	dw	0
c_ss	dw	0
c_ip	dw	0
c_cs	dw	0
c_fl	dw	0
c_code	db	8 dup (0)
c_stk	dw	8 dup (0)
crashln equ	$-crash

	even
kstack	dw	64 dup (0)
kstop	label	word
ivt	dw	512 dup (0)		;interrupt vectors as they were at launch

; int gexec(char far *program, void far *parmblock)   0, or the DOS error
_gexec	proc	near
	push	bp
	mov	bp,sp
	push	si
	push	di
	push	ds
	push	es
	mov	ah,34h			;address of the InDOS flag
	int	21h
	mov	word ptr cs:indos,bx
	mov	word ptr cs:indos+2,es
	mov	cs:c_valid,0
	mov	cs:armed,0
	cld
	xor	si,si
	mov	ds,si
	push	cs
	pop	es
	mov	di,offset ivt
	mov	cx,512
	rep	movsw
	xor	ax,ax
	mov	es,ax
	cli
	mov	word ptr es:[0*4],offset h0
	mov	word ptr es:[0*4+2],cs
	mov	word ptr es:[2*4],offset h2
	mov	word ptr es:[2*4+2],cs
	mov	word ptr es:[6*4],offset h6
	mov	word ptr es:[6*4+2],cs
	mov	word ptr es:[23h*4],offset h23
	mov	word ptr es:[23h*4+2],cs
	mov	cs:savss,ss
	mov	cs:savsp,sp
	mov	cs:active,1
	sti
	lds	dx,[bp+4]
	les	bx,[bp+8]
	mov	ax,4B00h
	int	21h
	cli
	mov	ss,cs:savss
	mov	sp,cs:savsp
	sti
	mov	cs:active,0
	jc	ge1
	xor	ax,ax
ge1:	push	ax
	cld
	xor	ax,ax			;put back only the vectors that are still ours
	mov	es,ax
	mov	bx,0*4
	call	unhook
	mov	bx,2*4
	call	unhook
	mov	bx,6*4
	call	unhook
	mov	bx,23h*4
	call	unhook
	cmp	cs:armed,0
	je	ge2
	mov	bx,21h*4
	call	unhook
ge2:
	pop	ax
	pop	es
	pop	ds
	pop	di
	pop	si
	pop	bp
	ret
_gexec	endp

unhook	proc	near
	mov	ax,cs
	cmp	es:[bx+2],ax
	jne	uh1
	cli
	mov	ax,cs:ivt[bx]
	mov	es:[bx],ax
	mov	ax,cs:ivt[bx+2]
	mov	es:[bx+2],ax
	sti
uh1:	ret
unhook	endp

; Ctrl-C ends the running program: far return with carry set.
h23	proc	far
	stc
	ret
h23	endp

; Only in place after an NMI found DOS busy.
h21:	push	ds
	push	si
	lds	si,cs:indos
	cmp	byte ptr [si],0
	pop	si
	pop	ds
	je	h2			;the program itself is calling: end it here
	jmp	cs:old21

h0:	mov	cs:c_type,0
	jmp	short caught
h6:	mov	cs:c_type,6
	jmp	short caught
h2:	mov	cs:c_type,2
caught:
	mov	cs:c_ax,ax
	mov	cs:c_bx,bx
	mov	cs:c_cx,cx
	mov	cs:c_dx,dx
	mov	cs:c_si,si
	mov	cs:c_di,di
	mov	cs:c_bp,bp
	mov	cs:c_ds,ds
	mov	cs:c_es,es
	mov	cs:c_ss,ss
	mov	bp,sp
	mov	ax,[bp]
	mov	cs:c_ip,ax
	mov	ax,[bp+2]
	mov	cs:c_cs,ax
	mov	ax,[bp+4]
	mov	cs:c_fl,ax
	lea	ax,[bp+6]
	mov	cs:c_sp,ax
	cld
	push	cs
	pop	es
	push	ss
	pop	ds
	mov	si,ax
	mov	di,offset c_stk
	mov	cx,8
	rep	movsw
	lds	si,dword ptr cs:c_ip
	mov	di,offset c_code
	mov	cx,4
	rep	movsw
	lds	si,cs:indos
	cmp	byte ptr [si],0
	jne	busy
	cmp	cs:active,0
	je	ignore
	mov	cs:c_valid,1
	mov	word ptr [bp],offset kill ;leave through IRET so that NMI works again
	mov	[bp+2],cs
	mov	word ptr [bp+4],0002h	;interrupts off
	iret
busy:
	cmp	cs:c_type,2
	jne	inside
	cmp	cs:active,0
	je	ignore
	cmp	cs:armed,0
	jne	ignore
	mov	cs:armed,1
	xor	ax,ax
	mov	ds,ax
	mov	ax,ds:[21h*4]
	mov	word ptr cs:old21,ax
	mov	ax,ds:[21h*4+2]
	mov	word ptr cs:old21+2,ax
	mov	word ptr ds:[21h*4],offset h21
	mov	ds:[21h*4+2],cs
	jmp	short ignore
inside:
	mov	cs:c_valid,2		;fault inside DOS: wait for the host
	sti
wedge:	hlt
	jmp	wedge
ignore:
	mov	ax,cs:c_ax
	mov	bx,cs:c_bx
	mov	cx,cs:c_cx
	mov	dx,cs:c_dx
	mov	si,cs:c_si
	mov	di,cs:c_di
	mov	ds,cs:c_ds
	mov	es,cs:c_es
	mov	bp,cs:c_bp
	iret

; End the current program, whatever state it left the machine in.
kill:
	push	cs
	pop	ss
	mov	sp,offset kstop
	cld
	mov	al,0Bh			;finish any hardware interrupt in progress
	out	0A0h,al
	in	al,0A0h
	or	al,al
	jz	k1
	mov	al,20h
	out	0A0h,al
	out	20h,al
k1:	mov	al,0Bh
	out	20h,al
	in	al,20h
	or	al,al
	jz	k2
	mov	al,20h
	out	20h,al
k2:	push	cs			;vectors may point into the dead program
	pop	ds
	xor	ax,ax
	mov	es,ax
	mov	si,offset ivt
	xor	di,di
	xor	bx,bx			;BX = interrupt number
k3:	cmp	bl,0
	je	k4
	cmp	bl,2
	je	k4
	cmp	bl,6
	je	k4
	cmp	bl,22h			;22-24, 2E, 2F belong to DOS and COMMAND
	je	k4
	cmp	bl,23h
	je	k4
	cmp	bl,24h
	je	k4
	cmp	bl,2Eh
	je	k4
	cmp	bl,2Fh
	je	k4
	movsw
	movsw
	jmp	short k5
k4:	add	si,4
	add	di,4
k5:	inc	bx
	cmp	bx,256
	jb	k3
	xor	al,al			;speaker off
	out	61h,al
	mov	al,EXIT_CRASH
	cmp	cs:c_type,2
	jne	k6
	mov	al,EXIT_KILL
k6:	mov	ah,4Ch
	sti
	int	21h

; int getcrash(struct crash *p)   copy and clear the last record
_getcrash proc	near
	push	bp
	mov	bp,sp
	push	si
	push	di
	push	ds
	push	es
	push	ds
	pop	es
	mov	di,[bp+4]
	push	cs
	pop	ds
	mov	si,offset crash
	mov	cx,crashln
	cld
	rep	movsb
	mov	al,cs:c_valid
	xor	ah,ah
	mov	cs:c_valid,0
	pop	es
	pop	ds
	pop	di
	pop	si
	pop	bp
	ret
_getcrash endp

; Ignore Ctrl-C in this program (children get h23 instead).
_ctlcoff proc	near
	push	ds
	push	cs
	pop	ds
	mov	dx,offset cret
	mov	ax,2523h
	int	21h
	pop	ds
	ret
_ctlcoff endp
cret:	iret

; Flush DOS buffers, then switch the machine off through the BIOS (APM).
_poweroff proc	near
	mov	ah,0Dh
	int	21h
	mov	ax,5301h		;connect
	xor	bx,bx
	int	15h
	mov	ax,530Eh		;announce version 1.2
	xor	bx,bx
	mov	cx,0102h
	int	15h
	mov	ax,5308h		;enable power management
	mov	bx,1
	mov	cx,1
	int	15h
	mov	ax,5307h		;all devices: off
	mov	bx,1
	mov	cx,3
	int	15h
	ret				;only if the BIOS refused
_poweroff endp

_halt	proc	near
	sti
	hlt
	ret
_halt	endp

_reboot proc	near
	mov	ah,0Dh
	int	21h
	mov	al,0FEh 		;reset line through the keyboard controller
	out	64h,al
rb1:	hlt
	jmp	rb1
_reboot endp

_TEXT	ends
	end
