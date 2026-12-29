	title	Epoch stage 1: master boot record
;
; The BIOS loads this sector at 0:7C00. It moves itself to 0:0600, loads
; stage 2 (16 sectors from cylinder 0, head 0, sector 3) at 0:8000 and jumps
; there. Partition entries and the 55AA signature are added by the installer,
; so the code must stay below 446 bytes.
;
_text	segment public 'code'
	assume	cs:_text,ds:_text
	org	0
start:
	cli
	xor	ax,ax
	mov	ss,ax
	mov	sp,7C00h
	mov	ds,ax
	mov	es,ax
	sti
	cld
	mov	si,sp
	mov	di,0600h
	mov	cx,256
	rep	movsw
	db	0EAh			;jmp 0:0600+moved
	dw	0600h + offset moved, 0
moved:
	mov	bp,5			;tries
again:
	mov	ax,0210h		;read 16 sectors
	mov	bx,8000h
	mov	cx,0003h
	mov	dx,0080h
	int	13h
	jnc	loaded
	xor	ax,ax			;reset the disk and try again
	mov	dl,80h
	int	13h
	dec	bp
	jnz	again
	mov	si,0600h + offset m_disk
	jmp	short fail
loaded:
	cmp	word ptr ds:[8002h],'PE' ;stage 2 carries the mark 'EP'
	mov	si,0600h + offset m_bad
	jne	fail
	db	0EAh
	dw	8000h, 0
fail:
	lodsb
	or	al,al
	jz	halt
	mov	ah,0Eh
	mov	bx,7
	int	10h
	jmp	fail
halt:
	jmp	halt
m_disk	db	'Epoch: cannot read the disk.',0
m_bad	db	'Epoch: stage 2 is missing.',0
_text	ends
	end	start
