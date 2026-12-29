	title	DIVZERO: divide by zero, to test crash handling
code	segment
	assume	cs:code,ds:code
	org	100h
start:	mov	ax,1234h
	xor	cx,cx
	div	cx
	mov	ax,4C00h
	int	21h
code	ends
	end	start
