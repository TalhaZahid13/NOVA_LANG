# code_generator.py — NovaLang 8086 Assembly Code Generator
#
# Emits MASM-compatible 8086 real-mode assembly from optimised TAC.
# Segment model : .MODEL SMALL  (.DATA + .CODE)
# I/O           : DOS INT 21h
# Registers     : AX BX CX DX SI DI  (16-bit general-purpose)
# Strategy      : AX = primary accumulator, BX = secondary operand.
#                 All variables live in .DATA as DW; temps too.
#                 Results are stored back to memory after each instruction,
#                 keeping the generated code simple and always correct.

# ── Built-in helper procedures ────────────────────────────────────────────────

_PRINT_INT_PROC = """\
;-------------------------------------------------------------
; PRINT_INT — prints signed integer in AX, then CR+LF
;-------------------------------------------------------------
PRINT_INT   PROC    NEAR
            PUSH    AX
            PUSH    BX
            PUSH    CX
            PUSH    DX
            CMP     AX, 0
            JGE     @@PI_POS
            PUSH    AX
            MOV     DL, '-'
            MOV     AH, 02h
            INT     21h
            POP     AX
            NEG     AX
@@PI_POS:
            MOV     BX, 10
            XOR     CX, CX
@@PI_PUSH:
            XOR     DX, DX
            DIV     BX
            PUSH    DX
            INC     CX
            TEST    AX, AX
            JNZ     @@PI_PUSH
@@PI_PRINT:
            POP     DX
            ADD     DL, '0'
            MOV     AH, 02h
            INT     21h
            LOOP    @@PI_PRINT
            MOV     DL, 0Dh
            MOV     AH, 02h
            INT     21h
            MOV     DL, 0Ah
            MOV     AH, 02h
            INT     21h
            POP     DX
            POP     CX
            POP     BX
            POP     AX
            RET
PRINT_INT   ENDP"""

_PRINT_STR_PROC = """\
;-------------------------------------------------------------
; PRINT_STR — prints '$'-terminated string whose offset is in
;             DX (DS already set), then CR+LF
;-------------------------------------------------------------
PRINT_STR   PROC    NEAR
            PUSH    AX
            PUSH    DX
            MOV     AH, 09h
            INT     21h
            MOV     DL, 0Dh
            MOV     AH, 02h
            INT     21h
            MOV     DL, 0Ah
            MOV     AH, 02h
            INT     21h
            POP     DX
            POP     AX
            RET
PRINT_STR   ENDP"""


# ── Helpers ───────────────────────────────────────────────────────────────────

def _is_const(val):
    if val is None:
        return False
    if val in ('true', 'false'):
        return True
    if isinstance(val, str) and val.startswith('"'):
        return True
    try:
        float(str(val))
        return True
    except (ValueError, TypeError):
        return False


def _imm(val):
    """Convert a TAC constant to an 8086 immediate literal."""
    if val == 'true':
        return '1'
    if val == 'false':
        return '0'
    if isinstance(val, str) and val.startswith('"'):
        return val          # handled as string separately
    return str(val)


def _masm_str(raw):
    """Strip surrounding quotes, escape for MASM DB directive."""
    s = raw
    if isinstance(s, str) and s.startswith('"') and s.endswith('"'):
        s = s[1:-1]
    # Replace internal single quotes with doubled single quotes for MASM
    return s.replace("'", "''")


def _op8086(op_sym):
    return {
        '+':  'ADD',  '-':  'SUB',
        '&&': 'AND',  '||': 'OR',
    }.get(op_sym)


# ── Main code generator ───────────────────────────────────────────────────────

class X86Generator:

    def __init__(self):
        self._data  = []        # .DATA section lines
        self._code  = []        # .CODE section lines (MAIN body)
        self._funcs = []        # additional PROC blocks
        self._decl  = set()     # already-declared variable names
        self._strs  = {}        # string_value -> label  (for print)
        self._str_vars = set()  # variable names that hold string offsets
        self._sc    = 0         # string constant counter
        self._cc    = 0         # comparison label counter
        self._in_func = None    # current function name (or None for MAIN)
        self._func_returned = False  # True after a 'return' in current function
        self._param_buf = []    # accumulated params before CALL

    # ── Emitters ──────────────────────────────────────────────────────────────

    def _e(self, line):
        """Emit a code line (into current function or MAIN)."""
        if self._in_func is not None:
            self._funcs.append(line)
        else:
            self._code.append(line)

    def _decl_var(self, name):
        if name not in self._decl:
            self._decl.add(name)
            self._data.append(f'        {name:<16} DW      0')

    def _decl_str(self, raw_val):
        """Declare a string constant, return its label."""
        if raw_val not in self._strs:
            self._sc += 1
            lbl = f'STR_{self._sc:03d}'
            self._strs[raw_val] = lbl
            s = _masm_str(raw_val)
            self._data.append(f"        {lbl:<16} DB      '{s}', '$'")
        return self._strs[raw_val]

    # ── Load helpers ──────────────────────────────────────────────────────────

    def _load_ax(self, val):
        """Put val into AX."""
        if _is_const(val):
            self._e(f'        MOV     AX, {_imm(val)}')
        else:
            self._decl_var(val)
            self._e(f'        MOV     AX, [{val}]')

    def _load_bx(self, val):
        """Put val into BX."""
        if _is_const(val):
            self._e(f'        MOV     BX, {_imm(val)}')
        else:
            self._decl_var(val)
            self._e(f'        MOV     BX, [{val}]')

    def _store_ax(self, dest):
        """Store AX to dest."""
        self._decl_var(dest)
        self._e(f'        MOV     [{dest}], AX')

    # ── Per-instruction generation ────────────────────────────────────────────

    def _gen(self, instr):
        op = instr.get('op')

        # ── Label ─────────────────────────────────────────────────────────────
        if op == 'label':
            self._e(f'{instr["label"]}:')
            return

        # ── Function begin ────────────────────────────────────────────────────
        if op == 'func_begin':
            name   = instr['func']
            params = instr.get('args') or []
            self._in_func = name
            self._func_returned = False
            self._funcs += [
                '',
                f';-------------------------------------------------------------',
                f'; FUNCTION  {name}',
                f';-------------------------------------------------------------',
                f'{name}       PROC    NEAR',
                f'        PUSH    BP',
                f'        MOV     BP, SP',
            ]
            for i, p in enumerate(params):
                offset = (i + 2) * 2   # BP+4 = first param (after saved BP + ret addr)
                self._decl_var(p)
                self._funcs.append(
                    f'        MOV     AX, [BP+{offset}]')
                self._funcs.append(
                    f'        MOV     [{p}], AX          ; param {p}')
            return

        # ── Function end ──────────────────────────────────────────────────────
        if op == 'func_end':
            if not self._func_returned:
                # No explicit return — emit default void return
                self._e('        POP     BP')
                self._e('        RET')
            self._funcs += [
                f'{self._in_func}       ENDP',
                '',
            ]
            self._in_func = None
            self._func_returned = False
            return

        # ── assign  dest = src ───────────────────────────────────────────────
        if op == 'assign':
            src  = instr['src1']
            dest = instr['dest']
            self._e(f'        ; {instr.get("text","")}')
            if isinstance(src, str) and src.startswith('"'):
                # String literal: store OFFSET of its .DATA label in the variable
                lbl = self._decl_str(src)
                self._decl_var(dest)
                self._e(f'        MOV     AX, OFFSET {lbl}')
                self._e(f'        MOV     [{dest}], AX')
                self._str_vars.add(dest)
            else:
                self._load_ax(src)
                self._store_ax(dest)
            return

        # ── binop  dest = src1  op  src2 ─────────────────────────────────────
        if op == 'binop':
            dest   = instr['dest']
            src1   = instr['src1']
            src2   = instr['src2']
            op_sym = instr['op_sym']
            self._e(f'        ; {instr.get("text","")}')

            if op_sym == '*':
                # MUL: AX = AX * BX  (result in DX:AX, we use AX)
                self._load_ax(src1)
                self._load_bx(src2)
                self._e('        MUL     BX')
                self._store_ax(dest)

            elif op_sym == '/':
                # IDIV: AX / BX  → quotient in AX
                self._load_ax(src1)
                self._e('        CWD')           # sign-extend AX → DX:AX
                self._load_bx(src2)
                self._e('        IDIV    BX')
                self._store_ax(dest)

            elif op_sym == '%':
                # IDIV: remainder in DX
                self._load_ax(src1)
                self._e('        CWD')
                self._load_bx(src2)
                self._e('        IDIV    BX')
                self._e(f'        MOV     AX, DX')
                self._store_ax(dest)

            elif op_sym in ('+', '-', '&&', '||'):
                asm = _op8086(op_sym)
                self._load_ax(src1)
                self._load_bx(src2)
                self._e(f'        {asm:<8}AX, BX')
                self._store_ax(dest)

            elif op_sym in ('==', '!=', '>', '<', '>=', '<='):
                # 8086 has no SETCC — use conditional jump idiom
                self._cc += 1
                n    = self._cc
                jcc  = {'==':'JE', '!=':'JNE', '>':'JG',
                        '<':'JL', '>=':'JGE', '<=':'JLE'}[op_sym]
                self._load_ax(src1)
                self._load_bx(src2)
                self._e(f'        CMP     AX, BX')
                self._e(f'        {jcc:<8}@@CMP_T_{n}')
                self._e(f'        MOV     AX, 0')
                self._e(f'        JMP     @@CMP_E_{n}')
                self._e(f'@@CMP_T_{n}:')
                self._e(f'        MOV     AX, 1')
                self._e(f'@@CMP_E_{n}:')
                self._store_ax(dest)
            return

        # ── unary_neg  dest = -src ────────────────────────────────────────────
        if op == 'unary_neg':
            self._e(f'        ; {instr.get("text","")}')
            self._load_ax(instr['src1'])
            self._e('        NEG     AX')
            self._store_ax(instr['dest'])
            return

        # ── unary_not  dest = !src ────────────────────────────────────────────
        if op == 'unary_not':
            self._e(f'        ; {instr.get("text","")}')
            self._load_ax(instr['src1'])
            self._e('        XOR     AX, 1')    # flip bit-0 (boolean NOT)
            self._store_ax(instr['dest'])
            return

        # ── if_false  if !src goto target ─────────────────────────────────────
        if op == 'if_false':
            self._e(f'        ; {instr.get("text","")}')
            self._load_ax(instr['src1'])
            self._e('        CMP     AX, 0')
            self._e(f'        JE      {instr["target"]}')
            return

        # ── if_true  if src goto target ───────────────────────────────────────
        if op == 'if_true':
            self._e(f'        ; {instr.get("text","")}')
            self._load_ax(instr['src1'])
            self._e('        CMP     AX, 1')
            self._e(f'        JE      {instr["target"]}')
            return

        # ── jump  goto target ─────────────────────────────────────────────────
        if op == 'jump':
            self._e(f'        JMP     {instr["target"]}')
            return

        # ── print  (show statement) ───────────────────────────────────────────
        if op == 'print':
            src = instr['src1']
            self._e(f'        ; {instr.get("text","")}')
            if isinstance(src, str) and src.startswith('"'):
                # Inline string literal
                lbl = self._decl_str(src)
                self._e(f'        LEA     DX, {lbl}')
                self._e('        CALL    PRINT_STR')
            elif src in self._str_vars:
                # Variable holding a string offset
                self._decl_var(src)
                self._e(f'        MOV     DX, [{src}]')
                self._e('        CALL    PRINT_STR')
            else:
                self._load_ax(src)
                self._e('        CALL    PRINT_INT')
            return

        # ── read  (take statement) ────────────────────────────────────────────
        if op == 'read':
            dest = instr['dest']
            self._e(f'        ; {instr.get("text","")}')
            # Simple: read a 16-bit integer from stdin via buffered input trick
            # We use INT 21h/0Ah for buffered input then convert ASCII to integer
            self._e('        ; -- read integer from stdin (simplified) --')
            self._e('        CALL    READ_INT')
            self._store_ax(dest)
            return

        # ── Function call ─────────────────────────────────────────────────────
        if op == 'param':
            self._param_buf.append(instr['src1'])
            return

        if op == 'call':
            self._e(f'        ; {instr.get("text","")}')
            for p in reversed(self._param_buf):
                if _is_const(p):
                    self._e(f'        MOV     AX, {_imm(p)}')
                    self._e('        PUSH    AX')
                else:
                    self._decl_var(p)
                    self._e(f'        MOV     AX, [{p}]')
                    self._e('        PUSH    AX')
            self._param_buf = []
            self._e(f'        CALL    {instr["func"]}')
            n = len(instr.get('args') or [])
            if n:
                self._e(f'        ADD     SP, {n * 2}')  # clean up stack args
            if instr.get('dest'):
                self._e(f'        MOV     [__ret], AX')
                self._decl_var('__ret')
                self._store_ax(instr['dest'])
            return

        # ── return ────────────────────────────────────────────────────────────
        if op == 'return':
            self._e(f'        ; {instr.get("text","")}')
            src = instr.get('src1')
            if src:
                self._load_ax(src)
            self._e('        POP     BP')
            self._e('        RET')
            self._func_returned = True
            return

    # ── Public API ────────────────────────────────────────────────────────────

    def generate(self, instrs):
        self._data, self._code, self._funcs = [], [], []
        self._decl, self._strs, self._str_vars = set(), {}, set()
        self._sc = self._cc = 0
        self._in_func = None
        self._func_returned = False
        self._param_buf = []
        self._in_func = None
        self._param_buf = []

        # ── Collect all variables / temps first (pre-scan) ───────────────────
        for instr in instrs:
            for field in ('dest', 'src1', 'src2'):
                v = instr.get(field)
                if v and not _is_const(v) and not (isinstance(v, str) and v.startswith('"')):
                    pass   # declared lazily via _decl_var

        # ── Generate code ─────────────────────────────────────────────────────
        for instr in instrs:
            self._gen(instr)

        # ── Assemble final output ─────────────────────────────────────────────
        lines = []

        lines += [
            '; ============================================================',
            '; NovaLang Compiler — 8086 Assembly Output',
            '; Model  : .MODEL SMALL',
            '; I/O    : DOS INT 21h',
            '; Assembler: MASM / TASM compatible',
            '; ============================================================',
            '',
            '        .MODEL  SMALL',
            '        .STACK  200h',
            '',
        ]

        # .DATA
        lines.append('        .DATA')
        lines += self._data
        lines.append('')

        # .CODE
        lines += [
            '        .CODE',
            '',
            '; ============================================================',
            '; MAIN entry point',
            '; ============================================================',
            'MAIN    PROC',
            '        MOV     AX, @DATA',
            '        MOV     DS, AX',
            '',
        ]
        lines += self._code
        lines += [
            '',
            '        ; -- normal exit --',
            '        MOV     AX, 4C00h',
            '        INT     21h',
            'MAIN    ENDP',
            '',
        ]

        # Helper procedures
        lines += [
            _PRINT_INT_PROC,
            '',
            _PRINT_STR_PROC,
            '',
        ]

        # User-defined functions
        if self._funcs:
            lines += self._funcs

        lines += [
            '        END     MAIN',
        ]

        # Build a human-readable register / variable summary
        reg_map = {}
        for name in sorted(self._decl):
            reg_map[name] = 'DS:[' + name + ']'

        return {
            'instructions': lines,
            'text':         '\n'.join(lines),
            'register_map': reg_map,
        }


# ── Public API ────────────────────────────────────────────────────────────────

def generate_code(optimized_instrs):
    """Generate 8086 assembly from optimised TAC.

    Returns:
        { 'instructions': list[str], 'text': str, 'register_map': dict }
    """
    return X86Generator().generate(optimized_instrs)
