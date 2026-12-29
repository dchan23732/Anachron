	title	CLEANRUN: clear free memory, then run the .EXE of the same name
;
; Some old tools read memory they never set and misbehave depending on what ran
; before. Copy this file next to such a tool as NAME.COM: DOS finds it before
; NAME.EXE, it clears all free memory and then runs NAME.EXE with the same
; arguments and exit code. Used for Microsoft's NOSRVBLD.
;
code	segment
	assume	cs:code,ds:code,es:code
	org	100h
start:
	mov	sp,offset stktop
	mov	bx,(offset stktop - offset start + 100h + 15) shr 4
	mov	ah,4Ah			;keep only what this program needs
	int	21h
	mov	bx,0FFFFh		;how much is free?
	mov	ah,48h
	int	21h
	or	bx,bx
	jz	nomem
	mov	ah,48h
	int	21h
	jc	nomem
	push	ax
	mov	dx,ax
	xor	ax,ax
	cld
clr:	mov	es,dx			;one paragraph at a time
	xor	di,di
	mov	cx,8
	rep	stosw
	inc	dx
	dec	bx
	jnz	clr
	pop	es
	mov	ah,49h
	int	21h
nomem:
	mov	es,ds:[2Ch]		;our own path follows the environment
	xor	di,di
	xor	al,al
	mov	cx,0FFFFh
fnd:	repne	scasb
	cmp	es:[di],al
	jne	fnd
	add	di,3
	mov	si,offset path
cpy:	mov	al,es:[di]
	mov	[si],al
	inc	di
	inc	si
	or	al,al
	jnz	cpy
	mov	word ptr [si-4],'XE'	;COM -> EXE
	mov	byte ptr [si-2],'E'
	push	cs
	pop	es
	mov	ax,cs
	mov	blk+4,ax
	mov	blk+8,ax
	mov	blk+12,ax
	mov	dx,offset path
	mov	bx,offset blk
	mov	ax,4B00h
	int	21h
	mov	al,255
	jc	quit
	mov	ah,4Dh
	int	21h
quit:	mov	ah,4Ch
	int	21h
blk	dw	0, 80h,0, 5Ch,0, 6Ch,0
path	db	80 dup (?)
	db	256 dup (?)
stktop	label	word
code	ends
	end	start
