	title	Epoch stage 2: choose a system slot and start it
;
; Two complete systems live on the disk, slot A and slot B. DOS uses the first
; FAT partition it finds, so Epoch chooses a slot by rewriting partition
; tables just before booting:
;
;   master boot record, entry 1     the chosen slot  -> becomes C:
;   work disk's partition header    link to the other -> becomes E:
;   (the work disk itself is always D:)
;
; State sector (cylinder 0, head 0, sector 2):
;   0  'EPOCHST1'
;   8  good     slot known to work (0=A, 1=B)
;   9  trial    slot to try once, or FFh for none
;   10 tried    1 = the trial slot has been started and not yet confirmed
;   11 running  slot that was started last
;   12 result   0 = none, 1 = last trial confirmed, 2 = last trial reverted
;   14 boots    word, number of starts
;   32 16-byte partition entry for slot A, 48 for slot B
;   64 16-byte link entry to slot A's partition header, 80 to slot B's
;   96 CX and DX for reading the work disk's partition header
;   511 checksum: all 512 bytes add up to 0 (mod 256)
; A factory copy is kept in sector 20 and used if the state is damaged.
;
STATE	equ	0A000h
MBR	equ	0A200h
EBR	equ	0A400h
BOOTS	equ	7C00h

_text	segment public 'code'
	assume	cs:_text,ds:_text
	org	0
base	equ	8000h
start:
	jmp	short go
	db	'EP'
go:
	xor	ax,ax
	mov	ds,ax
	mov	es,ax
	cld
	mov	cx,0002h
	call	readst
	jnc	have
	mov	cx,0014h		;factory copy, sector 20
	call	readst
	jnc	repaired
	mov	si,base + offset m_dead
	jmp	die
repaired:
	mov	si,base + offset m_rep
	call	print
have:
	inc	word ptr ds:[STATE+14]
	mov	al,ds:[STATE+8]		;the good slot, unless a trial is due
	cmp	byte ptr ds:[STATE+9],0FFh
	je	chosen
	cmp	byte ptr ds:[STATE+10],0
	jne	revert
	mov	byte ptr ds:[STATE+10],1
	mov	al,ds:[STATE+9]
	mov	si,base + offset m_try
	call	print
	jmp	short chosen
revert: 				;it was started once and never confirmed
	mov	byte ptr ds:[STATE+9],0FFh
	mov	byte ptr ds:[STATE+10],0
	mov	byte ptr ds:[STATE+12],2
	mov	si,base + offset m_rev
	call	print
chosen:
	mov	ds:[STATE+11],al
	mov	si,base + offset m_hint
	call	print
	mov	bx,ds:[046Ch]		;about a third of a second to press Shift
hold:	test	byte ptr ds:[0417h],3
	jnz	menu
	mov	ax,ds:[046Ch]
	sub	ax,bx
	cmp	ax,6
	jb	hold
	jmp	short nomenu
menu:
	mov	si,base + offset m_menu
	call	print
ask:
	xor	ah,ah
	int	16h
	or	al,20h
	cmp	al,'a'
	je	picked
	cmp	al,'b'
	jne	ask
picked:
	sub	al,'a'
	mov	ds:[STATE+11],al
nomenu:
	call	writest 		;record the choice before starting it
	jnc	wrote
	jmp	diskerr
wrote:

	mov	si,base + offset m_slot
	call	print
	mov	al,ds:[STATE+11]
	add	al,'A'
	call	putc
	mov	si,base + offset m_nl
	call	print
;
; Entry 1 of the master boot record becomes the chosen slot.
;
	mov	bx,MBR
	mov	cx,0001h
	mov	dx,0080h
	mov	ax,0201h
	call	disk
	jnc	gotmbr
	jmp	diskerr
gotmbr:
	mov	al,ds:[STATE+11]
	mov	si,STATE+32
	mov	di,MBR+1BEh
	call	place
	je	mbrok			;already right: leave it alone
	mov	bx,MBR
	mov	cx,0001h
	mov	dx,0080h
	mov	ax,0301h
	call	disk
	jc	diskerr
mbrok:
;
; Entry 2 of the work disk's header links to the other slot.
;
	mov	bx,EBR
	mov	cx,ds:[STATE+96]
	mov	dx,ds:[STATE+98]
	mov	ax,0201h
	call	disk
	jc	diskerr
	mov	al,ds:[STATE+11]
	xor	al,1
	mov	si,STATE+64
	mov	di,EBR+1CEh
	call	place
	je	ebrok
	mov	bx,EBR
	mov	cx,ds:[STATE+96]
	mov	dx,ds:[STATE+98]
	mov	ax,0301h
	call	disk
	jc	diskerr
ebrok:
;
; Load the slot's boot sector and start it.
;
	mov	dx,ds:[MBR+1BEh]
	mov	cx,ds:[MBR+1C0h]
	mov	dl,80h
	mov	bx,BOOTS
	mov	ax,0201h
	call	disk
	jc	diskerr
	cmp	word ptr ds:[BOOTS+510],0AA55h
	mov	si,base + offset m_nosys
	jne	die
	mov	si,MBR+1BEh
	mov	bp,si
	mov	dl,80h
	db	0EAh
	dw	7C00h, 0

diskerr:
	mov	si,base + offset m_disk
die:	call	print
hang:	jmp	hang

; Copy 16-byte entry number AL from the table at SI to DI. ZF = was the same.
place:
	xor	ah,ah
	mov	cl,4
	shl	ax,cl
	add	si,ax
	push	si
	push	di
	mov	cx,8
	repe	cmpsw
	pop	di
	pop	si
	je	placed
	mov	cx,8
	rep	movsw
	or	sp,sp			;clear ZF
placed: ret

; BIOS disk call with retries. AX,BX,CX,DX as for INT 13h. CF = failed.
disk:
	mov	bp,5
dk1:	push	ax
	push	bx
	push	cx
	push	dx
	int	13h
	pop	dx
	pop	cx
	pop	bx
	pop	ax
	jnc	dk2
	push	ax
	xor	ah,ah
	int	13h
	pop	ax
	dec	bp
	jnz	dk1
	stc
dk2:	ret

; Read the state sector at CX and check it. CF = unusable.
readst:
	mov	bx,STATE
	mov	dx,0080h
	mov	ax,0201h
	call	disk
	jc	rsbad
	mov	si,STATE
	mov	di,base + offset magic
	mov	cx,4
	repe	cmpsw
	jne	rsbad
	call	sum
	or	al,al
	jnz	rsbad
	clc
	ret
rsbad:	stc
	ret

sum:	mov	si,STATE
	mov	cx,512
	xor	ah,ah
sm1:	lodsb
	add	ah,al
	loop	sm1
	mov	al,ah
	ret

writest:
	mov	byte ptr ds:[STATE+511],0
	call	sum
	neg	al
	mov	ds:[STATE+511],al
	mov	bx,STATE
	mov	cx,0002h
	mov	dx,0080h
	mov	ax,0301h
	jmp	disk

print:	push	ax
pr1:	lodsb
	or	al,al
	jz	pr2
	call	putc
	jmp	pr1
pr2:	pop	ax
	ret
putc:	push	bx
	mov	ah,0Eh
	mov	bx,7
	int	10h
	pop	bx
	ret

magic	db	'EPOCHST1'
m_slot	db	'Epoch: starting slot ',0
m_try	db	'Epoch: trial start of a new system',13,10,0
m_rev	db	'Epoch: the trial system was not confirmed; going back',13,10,0
m_rep	db	'Epoch: boot state was damaged; repaired from the factory copy',13,10,0
m_hint	db	'Epoch: hold Shift to choose a system',13,10,0
m_menu	db	'Epoch: press A or B to choose a slot',13,10,0
m_dead	db	'Epoch: no usable boot state.',0
m_disk	db	'Epoch: disk error.',0
m_nosys db	'Epoch: this slot has no boot sector.',0
m_nl	db	13,10,0
_text	ends
	end	start
