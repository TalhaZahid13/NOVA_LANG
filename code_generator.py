# code_generator.py — NovaLang Assembly-like Code Generator
#
# Generates pseudo-assembly from optimized TAC.
# Register set: R0-R7 (general purpose) + RET (return value)
# Strategy: linear scan allocator — allocate on first use, spill LRU when full.

import copy

REGISTERS = [f'R{i}' for i in range(8)]
RET_REG   = 'RET'


class RegisterAllocator:
    """Simple linear-scan style allocator with LRU spill."""

    def __init__(self):
        self._reg_to_var  = {}   # reg  -> var name currently held
        self._var_to_reg  = {}   # var  -> register
        self._lru         = []   # MRU at end, LRU at start
        self._spill_mem   = {}   # var -> spill slot label
        self._spill_count = 0
        self.assembly     = []   # emitted assembly lines

    # ── Register management ───────────────────────────────────────────────────

    def _spill_label(self, var):
        if var not in self._spill_mem:
            self._spill_count += 1
            self._spill_mem[var] = f'__spill_{var}'
        return self._spill_mem[var]

    def _free_reg(self, reg):
        if reg in self._reg_to_var:
            old = self._reg_to_var.pop(reg)
            self._var_to_reg.pop(old, None)
            if old in self._lru:
                self._lru.remove(old)

    def _evict_lru(self):
        """Spill the least-recently-used variable to memory."""
        if not self._lru:
            return None
        victim_var = self._lru.pop(0)
        victim_reg = self._var_to_reg.pop(victim_var, None)
        if victim_reg:
            slot = self._spill_label(victim_var)
            self.assembly.append(f'    STORE {slot}, {victim_reg}    ; spill {victim_var}')
            self._reg_to_var.pop(victim_reg, None)
            return victim_reg
        return None

    def _get_free_reg(self):
        used = set(self._var_to_reg.values())
        for r in REGISTERS:
            if r not in used:
                return r
        return self._evict_lru()

    def _touch(self, var):
        if var in self._lru:
            self._lru.remove(var)
        self._lru.append(var)

    # ── Public interface ───────────────────────────────────────────────────────

    def load(self, var):
        """Ensure var is in a register; return the register name."""
        if var in self._var_to_reg:
            self._touch(var)
            return self._var_to_reg[var]

        reg = self._get_free_reg()
        if not reg:
            reg = REGISTERS[0]   # fallback (should not happen with 8 regs)

        # Was it spilled?
        if var in self._spill_mem:
            slot = self._spill_mem[var]
            self.assembly.append(f'    LOAD {reg}, {slot}    ; reload {var}')
        else:
            self.assembly.append(f'    LOAD {reg}, {var}')

        self._reg_to_var[reg] = var
        self._var_to_reg[var] = reg
        self._touch(var)
        return reg

    def load_const(self, val):
        """Load a constant into a fresh register; return the register.

        Registers the allocated register with a synthetic placeholder name so
        _get_free_reg() cannot hand it out again to the next load_const call
        within the same instruction.  Without this, both operands of a binop
        land in the same register and e.g. ADD R2, R2 computes src2+src2
        instead of src1+src2.
        """
        reg = self._get_free_reg() or REGISTERS[0]
        self.assembly.append(f'    MOV  {reg}, {val}')
        placeholder = f'__k{self._spill_count}'
        self._spill_count += 1
        old = self._reg_to_var.get(reg)
        if old:
            self._var_to_reg.pop(old, None)
            if old in self._lru:
                self._lru.remove(old)
        self._reg_to_var[reg] = placeholder
        self._var_to_reg[placeholder] = reg
        self._lru.append(placeholder)
        return reg

    def store(self, reg, var):
        """Write register back to a named variable memory location."""
        self.assembly.append(f'    STORE {var}, {reg}')

    def assign_reg(self, reg, var):
        """Record that reg now holds var (without emitting STORE)."""
        old = self._reg_to_var.get(reg)
        if old and old != var:
            self._var_to_reg.pop(old, None)
            if old in self._lru:
                self._lru.remove(old)
        self._reg_to_var[reg] = var
        self._var_to_reg[var] = reg
        self._touch(var)

    def invalidate(self, var):
        reg = self._var_to_reg.pop(var, None)
        if reg:
            self._reg_to_var.pop(reg, None)
        if var in self._lru:
            self._lru.remove(var)


class CodeGenerator:
    def __init__(self):
        self.assembly    = []
        self.reg_map     = {}   # maps variable names to their last assigned register
        self._param_buf  = []   # accumulated params before a call
        self._label_set  = set()

    # ── Helpers ───────────────────────────────────────────────────────────────

    def _emit(self, line):
        self.assembly.append(line)

    def _is_const(self, val):
        if val is None:
            return False
        if val in ('true', 'false'):
            return True
        if isinstance(val, str) and val.startswith('"'):
            return True
        try:
            float(val)
            return True
        except (ValueError, TypeError):
            return False

    # ── Main generation ───────────────────────────────────────────────────────

    def generate(self, instrs):
        """Generate assembly from an optimized TAC instruction list."""
        self.assembly = []
        # Use a fresh allocator per function / global segment
        alloc = RegisterAllocator()
        alloc.assembly = self.assembly   # share the output list

        self._emit('; ======================================================')
        self._emit('; NovaLang Assembly Output')
        self._emit('; ======================================================')
        self._emit('; Registers: R0-R7 (general), RET (return value)')
        self._emit('')

        self._param_buf = []

        for instr in instrs:
            self._gen_instr(instr, alloc)

        self._emit('')
        self._emit('; ======================================================')
        self._emit('; END OF PROGRAM')
        self._emit('; ======================================================')

        # Build register map from allocator state
        reg_map = {}
        for var, reg in alloc._var_to_reg.items():
            reg_map[reg] = var

        return {
            'instructions': list(self.assembly),
            'text': '\n'.join(self.assembly),
            'register_map': reg_map,
        }

    # ── Per-instruction code generation ───────────────────────────────────────

    def _gen_instr(self, instr, alloc):
        op = instr.get('op')

        # ── Labels ────────────────────────────────────────────────────────────
        if op == 'label':
            self._emit(f'{instr["label"]}:')
            return

        # ── Function boundaries ───────────────────────────────────────────────
        if op == 'func_begin':
            args = ', '.join(instr.get('args') or [])
            self._emit(f'')
            self._emit(f'; --- FUNCTION {instr["func"]}({args}) ---')
            self._emit(f'FUNCTION {instr["func"]}:')
            self._emit(f'    PUSH BP')
            self._emit(f'    MOV  BP, SP')
            # parameters are passed on the stack — reference them by name
            for i, p in enumerate(instr.get('args') or []):
                self._emit(f'    LOAD R{i % 8}, [BP+{(i+1)*4}]    ; param {p}')
                alloc.assign_reg(f'R{i % 8}', p)
            return

        if op == 'func_end':
            self._emit(f'    POP  BP')
            self._emit(f'    RET')
            self._emit(f'END_FUNCTION')
            self._emit(f'')
            return

        # ── Simple assignment ─────────────────────────────────────────────────
        if op == 'assign':
            dest = instr['dest']
            src  = instr['src1']
            if self._is_const(src):
                reg = alloc.load_const(src)
            else:
                reg = alloc.load(src)
            self._emit(f'    STORE {dest}, {reg}')
            alloc.assign_reg(reg, dest)
            return

        # ── Binary operation ──────────────────────────────────────────────────
        if op == 'binop':
            dest   = instr['dest']
            src1   = instr['src1']
            src2   = instr['src2']
            op_sym = instr['op_sym']

            if self._is_const(src1):
                r1 = alloc.load_const(src1)
            else:
                r1 = alloc.load(src1)

            if self._is_const(src2):
                r2 = alloc.load_const(src2)
            else:
                r2 = alloc.load(src2)

            asm_op = self._op_to_asm(op_sym)

            if op_sym in ('==', '!=', '>', '<', '>=', '<='):
                self._emit(f'    CMP  {r1}, {r2}')
                self._emit(f'    {asm_op} {dest}')
                # Result is a boolean stored in dest's location as 0/1
                alloc.assign_reg(r1, dest)
            else:
                self._emit(f'    {asm_op} {r1}, {r2}')
                alloc.assign_reg(r1, dest)

            return

        # ── Unary operations ──────────────────────────────────────────────────
        if op == 'unary_neg':
            src = instr['src1']
            r   = alloc.load(src) if not self._is_const(src) else alloc.load_const(src)
            self._emit(f'    NEG  {r}')
            alloc.assign_reg(r, instr['dest'])
            return

        if op == 'unary_not':
            src = instr['src1']
            r   = alloc.load(src) if not self._is_const(src) else alloc.load_const(src)
            self._emit(f'    NOT  {r}')
            alloc.assign_reg(r, instr['dest'])
            return

        # ── Conditional jump ──────────────────────────────────────────────────
        if op == 'if_false':
            src = instr['src1']
            r   = alloc.load(src) if not self._is_const(src) else alloc.load_const(src)
            self._emit(f'    CMP  {r}, 0')
            self._emit(f'    JE   {instr["target"]}')
            return

        if op == 'if_true':
            src = instr['src1']
            r   = alloc.load(src) if not self._is_const(src) else alloc.load_const(src)
            self._emit(f'    CMP  {r}, 1')
            self._emit(f'    JE   {instr["target"]}')
            return

        # ── Unconditional jump ────────────────────────────────────────────────
        if op == 'jump':
            self._emit(f'    JMP  {instr["target"]}')
            return

        # ── Function call ─────────────────────────────────────────────────────
        if op == 'param':
            self._param_buf.append(instr['src1'])
            return

        if op == 'call':
            for p in self._param_buf:
                if self._is_const(p):
                    rp = alloc.load_const(p)
                else:
                    rp = alloc.load(p)
                self._emit(f'    PUSH {rp}')
            self._param_buf = []
            self._emit(f'    CALL {instr["func"]}')
            if instr.get('dest'):
                self._emit(f'    MOV  R0, {RET_REG}')
                alloc.assign_reg('R0', instr['dest'])
            return

        # ── Return ────────────────────────────────────────────────────────────
        if op == 'return':
            src = instr.get('src1')
            if src:
                r = alloc.load(src) if not self._is_const(src) else alloc.load_const(src)
                self._emit(f'    MOV  {RET_REG}, {r}')
            self._emit(f'    POP  BP')
            self._emit(f'    RET')
            return

        # ── Print ─────────────────────────────────────────────────────────────
        if op == 'print':
            src = instr['src1']
            if self._is_const(src):
                self._emit(f'    PRINT {src}')
            else:
                r = alloc.load(src)
                self._emit(f'    PRINT {r}')
            return

        # ── Read ──────────────────────────────────────────────────────────────
        if op == 'read':
            dest = instr['dest']
            self._emit(f'    READ R0')
            self._emit(f'    STORE {dest}, R0')
            alloc.assign_reg('R0', dest)
            return

    # ── Operator mapping ──────────────────────────────────────────────────────

    def _op_to_asm(self, op_sym):
        return {
            '+':  'ADD',  '-':  'SUB',  '*':  'MUL',
            '/':  'DIV',  '%':  'MOD',
            '==': 'SETE', '!=': 'SETNE',
            '>':  'SETG', '<':  'SETL',
            '>=': 'SETGE','<=': 'SETLE',
            '&&': 'AND',  '||': 'OR',
        }.get(op_sym, 'NOP')


# ── Public API ────────────────────────────────────────────────────────────────

def generate_code(optimized_instrs):
    """Generate assembly-like code from optimized TAC.

    Returns:
        { 'instructions': list[str], 'text': str, 'register_map': dict }
    """
    cg = CodeGenerator()
    return cg.generate(optimized_instrs)
