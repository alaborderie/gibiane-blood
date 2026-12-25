"""A deck read the way Blood reads it, without running it.

Follows src/lexer.blood (tokens, comments), src/parser.blood (statements,
quoted infix) and Machine.values in src/machine.blood (which word is called and
which are only its arguments). Operators are those of src/operator.blood.

A procedure hides the operator of the same name from the moment its DEBPROC is
executed, inside bodies too: a body is read with the definitions active at its
first call, or at its own definition if nothing calls it. Infix operators are
never hidden.

Where the answer depends on the path taken (a name defined in a branch, a loop
or around a procedure), nothing is claimed and the name lands in `ambiguous`.
A deck the parser would refuse runs nothing and claims nothing.

`OPTI` is read as `Machine.options` reads it, a keyword then its value, so a
value is never taken for a keyword. As in Machine.values, `OPTI` and `SORT`
written infix read what stands on their left first. Whether `TRAC 'SVG'` is on
is followed in execution order, procedures at their calls, each with the
definition then in force; a `TRAC` or `DESS` is `drawn` only where it is surely
on. A procedure called before its `DEBPROC` leaves the state unknown.

A call read here is only exposure. `witnesses` is the one narrow case where a
run that ends without error proves the call was executed and shows its result:
a top-level `V = OPERATOR ...;` and a top-level `MESS 'LABEL' V;`, where the
literal is the whole label.

MESS prints every operand, those on its left included, on one line. So a line
starts with a known text only when MESS leads its statement and a literal
follows. Any other MESS anywhere in the deck voids every witness.
"""
import pathlib
import re
import string

_TABLE = (pathlib.Path(__file__).resolve().parent.parent / "src"
          / "operator.blood").read_text(encoding="utf-8")
# Operator.makes_mesh: `COUL` chains after them.
MESH_MAKERS = frozenset(name.upper() for name in re.findall(
    r"\.(\w+)", _TABLE.split("fn Operator.makes_mesh(op: Operator) -> bool {")[1]
    .split("}")[0]))
_TABLE = _TABLE.split("match syntax.four(name)")[1].split("_ => return")[0]
OPERATORS = frozenset(re.findall(r'"([A-Z_0-9]+)"', _TABLE))
# Operator.stands_alone: called even as a lone word on the right of `=`.
STANDS_ALONE = {"TABL", "PROG", "LECT", "MOTS", "TASS"}
# Variables the machine defines before the first line.
CONSTANTS = {"VRAI", "FAUX"}
WORD_INFIX = {"ET", "OU", "EGA", "NEG"}
QUOTED_INFIX = WORD_INFIX | {"+", "-", "*", "/", "**", "<", ">", "<EG", "<=",
                             ">EG", ">="}

LEXEME = re.compile(
    r"(?P<newline>\n)|(?P<blank>[ \t\r,:\u00a0]+)"
    r"|(?P<string>'(?:[^'\n]|'')*')"
    r"|(?P<digits>\d+(?=[A-Za-z_&@%#!$\u00a1-\u07ff])(?![EeDd][+-]?\d)"
    r"(?!(?:ET|OU|EGA|NEG)(?![A-Za-z0-9_&@%#!$\u00a1-\u07ff]))"
    r"[A-Za-z0-9_&@%#!$\u00a1-\u07ff]*)"
    r"|(?P<name>[A-Za-z_&@%#!$\u00a1-\u07ff][A-Za-z0-9_&@%#!$\u00a1-\u07ff]*)"
    r"|(?P<number>[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[EeDd][+-]?\d+)?)"
    r"|(?P<op>\*\*|[<>]EG(?![A-Za-z0-9_&@%#!$\u00a1-\u07ff])|<=|>=|[-+*/<>])"
    r"|(?P<punct>[();=.])|(?P<bad>.)", re.I | re.A)

_ASCII_UPPER = str.maketrans(string.ascii_lowercase, string.ascii_uppercase)

# The text of a `COMM`, up to a `;`, an `=` or a quote never closed.
COMMENT = re.compile(r"(?:'(?:[^'\n]|'')*'|[<>]=|(?<=\n)\*[^\n]*|[^'=;])*")
UNREAD = re.compile(r"'(?:[^'\n]|'')*'|(?<=\n)\*[^\n]*")

# The `OPTI` keywords of src/ops_data.blood that take one value.
OPTI_VALUED = {"DIME", "ELEM", "MODE", "DENS", "ERRE", "ECHO", "TRAC", "SORT",
               "SAUV", "REST", "ISOV", "EPTR", "FTRA", "POTR", "LANG", "OMBR",
               "POLI", "COSC", "CADR", "DEBU", "IMPI", "COUL", "NORM"}
# persist.format_word: may stand before or after the file of `SAUV` or `REST`.
FILE_FORMS = {"FORM", "FORMAT", "FORMATE"}
# Taken wherever they follow `MODE PLAN`.
PLANE_FLAGS = {"CONT", "GENE", "DEFO"}


def settings(flow, procs, seen=None):
    """Every value `TRAC 'SVG'` may be set to in `flow`, each body read once
    for the same procedures in force."""
    seen = set() if seen is None else seen
    for event in flow:
        kind = event[0]
        if kind == "unless":
            if event[1] not in procs:
                yield from settings(event[2], procs, seen)
                continue
            kind, event = "call", ("call", event[1], False)
        if kind == "set":
            yield event[1]
        elif kind == "call":
            if event[1] in procs:
                body = procs[event[1]]
                inner = {k: v for k, v in procs.items() if k != event[1]}
                read = (id(body), frozenset(inner))
                if read not in seen:
                    seen.add(read)
                    yield from settings(body, inner, seen)
            elif event[2]:
                yield None
        elif kind == "loop":
            if event[2] != 0:
                yield from settings(event[1], procs, seen)
        elif kind == "if":
            for branch in event[1]:
                yield from settings(branch, procs, seen)


class Refused(ValueError):
    """The parser would not accept the script."""


def ascii_upper(text):
    """std.text.ascii_upper_str: other letters keep their case."""
    return text.translate(_ASCII_UPPER)


def four(name):
    """syntax.four: the engine knows names and options by four characters."""
    return ascii_upper(name)[:4]


def comment_end(text, start):
    """Where the `COMM` whose text starts at `start` ends; None if it assigns."""
    end = COMMENT.match(text, start).end()
    if text[end:end + 1] == "=":
        return None
    if text[end:end + 1] != ";":
        raise Refused("comment without a semicolon")
    if set("()") & set(UNREAD.sub("", text[start:end])):
        raise Refused("parenthesis in a comment")
    return end + 1


def tokenize(text):
    tokens, position = [], 0
    fresh_line = spaced = True
    declared, start = set(), 0

    def ends_operand():
        return bool(tokens) and tokens[-1][0] in ("int", "name", "string", ")")

    while position < len(text):
        column_one = position == 0 or text[position - 1] == "\n"
        at_start = not tokens or tokens[-1][0] == ";"
        if text[position] == "*" and (column_one or (fresh_line and at_start)):
            end = text.find("\n", position)
            position = len(text) if end < 0 else end
            continue
        match = LEXEME.match(text, position)
        kind, piece = match.lastgroup, match.group()
        # `1ERPAS` is a name.
        if kind == "digits":
            kind = "name"
        if kind == "number" and piece[0] in "+-" and (
                not (spaced or not ends_operand())
                or LEXEME.match(text, position + 1).lastgroup == "digits"):
            kind, piece = "op", piece[0]
        # `T . 1` and `A.5`: a glued dot after an operand is an index.
        if (kind == "number" and piece[0] == "." and not spaced
                and ends_operand()):
            kind, piece = "punct", "."
        # src/lexer.blood: right after a glued index dot only an integer is read.
        if (kind == "number" and not spaced and tokens
                and tokens[-1][0] == "."):
            piece = re.match(r"[-+]?\d*", piece).group() or piece
        # `TAB1.<CHAMX1`: after a dot, a `<` glued to a name begins an index.
        if piece == "<" and tokens and tokens[-1][0] == ".":
            word = LEXEME.match(text, position + 1) if position + 1 < len(text) else None
            if word and word.lastgroup == "name":
                tokens.append(("string", "<" + ascii_upper(word.group())))
                position = word.end()
                fresh_line = spaced = False
                continue
        position += len(piece)
        if kind == "newline":
            fresh_line = spaced = True
            continue
        if kind == "blank":
            spaced = True
            continue
        fresh_line = spaced = False
        if kind == "bad":
            raise Refused(f"unexpected character {piece!r}")
        if kind in ("string", "name"):
            word = ascii_upper(piece if kind == "name" else piece[1:-1].replace("''", "'"))
            if at_start and four(word) == "COMM" and word not in declared:
                end = comment_end(text, position)
                if end is not None:
                    position = end
                    continue
        if kind == "string":
            tokens.append(("string", piece[1:-1].replace("''", "'")))
        elif kind == "name":
            upper = ascii_upper(piece)
            tokens.append(("op" if upper in WORD_INFIX else "name", upper))
        elif kind == "number":
            tokens.append(("int", piece))
        elif kind == "op":
            tokens.append(("op", ascii_upper(piece)))
        else:
            if piece == ";":
                # A procedure is defined by a whole instruction without `=`.
                ended = tokens[start:]
                if (len(ended) > 1 and ended[1][0] == "name"
                        and keyword(ended) == "DEBP"):
                    declared.add(ended[1][1])
                start = len(tokens) + 1
            tokens.append((piece, piece))
    if tokens and tokens[-1][0] != ";":
        raise Refused("statement without a semicolon")
    return tokens


class Statement:
    """The expression parser, over the tokens before one `;`."""

    def __init__(self, tokens):
        self.tokens, self.at = tokens, 0

    def peek(self):
        return self.tokens[self.at] if self.at < len(self.tokens) else (";", ";")

    def take(self):
        token = self.peek()
        self.at += 1
        return token

    def infix(self):
        kind, value = self.peek()
        if kind == "op":
            return value
        if kind == "string" and ascii_upper(value) in QUOTED_INFIX:
            # Last operand of a sequence: plain text.
            following = self.tokens[self.at + 1:self.at + 2]
            if following and following[0][0] != ")":
                return ascii_upper(value)
        return None

    def operand(self):
        return self.chained(self.primary())

    def chained(self, left):
        while (operator := self.infix()) is not None:
            self.at += 1
            left = ("binary", operator, left, self.primary())
        return left

    def primary(self):
        kind, value = self.take()
        if kind in ("int", "string", "name"):
            node = (kind, value)
        elif kind == "op" and value == "-":
            return ("binary", "*", ("int", "-1"), self.primary())
        elif kind == "op" and value == "+":
            node = self.primary()
        elif kind == "(":
            node = self.sequence()
            if self.take()[0] != ")":
                raise Refused("missing )")
        else:
            raise Refused(f"unexpected {value!r}")
        while self.peek()[0] == ".":
            self.at += 1
            if self.peek()[0] in ("op", ")", ";"):
                # A dot with no index after it changes nothing.
                node = ("dotted", node)
                break
            node = ("index", node, self.index_key())
        return node

    def index_key(self):
        kind, value = self.take()
        if kind in ("int", "string", "name"):
            return (kind, value)
        if kind == "(":
            node = self.sequence()
            if self.take()[0] == ")":
                return node
        raise Refused("table index expected")

    def prefix(self):
        """The arithmetic or comparison sign in front of its operands."""
        kind, value = self.peek()
        value = ascii_upper(value)
        if kind not in ("op", "string") or value in WORD_INFIX \
                or value not in QUOTED_INFIX or (kind, value) == ("op", "-"):
            return None
        if kind == "string":
            following = (self.tokens[self.at + 1:self.at + 2] or [(";", ";")])[0]
            if (following[0] in (")", ";", ".")
                    or following[0] == "op" and following[1] not in "+-"
                    or following[0] == "string"
                    and ascii_upper(following[1]) in QUOTED_INFIX):
                return None
        self.at += 1
        return value

    def prefixed(self, operator):
        if self.peek()[0] in (")", ";"):
            raise Refused("operands expected")
        first = self.primary()
        if self.peek()[0] not in (")", ";") and self.infix() is None:
            first = ("binary", operator, first, self.primary())
        elif operator == "-":
            first = ("binary", "*", ("int", "-1"), first)
        elif operator != "+":
            raise Refused("two operands expected")
        items = [self.chained(first)]
        while self.peek()[0] not in (")", ";"):
            items.append(self.operand())
        return ("sequence", items if len(items) == 1
                else [("string", operator)] + items)

    def sequence(self):
        operator = self.prefix()
        if operator:
            return self.prefixed(operator)
        items = []
        kind, value = self.peek()
        if kind == "op" and value in WORD_INFIX:
            items.append(("string", value))
            self.at += 1
        while self.peek()[0] not in (")", ";"):
            items.append(self.operand())
        if not items:
            raise Refused("empty expression")
        return ("sequence", items)

    def end(self):
        if self.at < len(self.tokens):
            raise Refused("trailing tokens")


def statements(tokens):
    current = []
    for token in tokens:
        if token[0] == ";":
            if current:
                yield current
            current = []
        else:
            current.append(token)


def keyword(tokens):
    """The instruction word of a statement that is not an assignment."""
    if any(kind == "=" for kind, _ in tokens):
        return ""
    kind, value = tokens[0]
    if kind not in ("name", "string"):
        return ""
    value = ascii_upper(value)
    return four(value) if value == "SI" or len(value) >= 3 else ""


def assigned(tokens):
    """Plain names left of `=`."""
    kinds = [kind for kind, _ in tokens]
    if "=" not in kinds:
        return []
    left = tokens[:kinds.index("=")]
    return [value for i, (kind, value) in enumerate(left)
            if kind == "name"
            and (i == 0 or left[i - 1] not in ((".", "."), ("op", "*")))
            and (i + 1 == len(left) or left[i + 1][0] != ".")]


class Deck:
    """What one deck calls.

    `calls` holds (operator, literal words, operators behind its operands).
    `drawn` indexes the `calls` of `TRAC` and `DESS` made while SVG output is
    surely on. `options` holds the (keyword, value) pairs of `OPTI`, both four
    characters, the value None when not literal; `formats` the format word of
    each `SORT`.
    `ops` adds the instruction words, `constants` the predefined names read,
    `keys` are quoted table indexes, `real_keys`
    the real numbers written as indexes, `words` every quoted string, `params` the marks of procedure parameters, `code` the
    source without comments, upper-cased, with empty strings. `variants` holds
    (operator, its first argument) where that argument is a literal word.
    `hiding` names the procedures that a call, reachable from the top level,
    runs in place of the operator they hide; the body of `REPE name 0` is not
    reachable, nor is a branch of `SI VRAI` or `SI FAUX` never taken, unless
    that name may have been assigned by then. `witnesses` maps
    a printed label to the (operator, operators behind) that produced it.
    """

    def __init__(self, case_id, text):
        self.case_id = case_id
        self._reset()
        self.words = set()
        lines = text.splitlines()
        kept = [line for line in lines if not line.lstrip().startswith("*")]
        self.commented = len(kept) < len(lines)
        self.code = ascii_upper(re.sub(r"'[^'\n]*'", "''", "\n".join(kept)))
        self.unparsed = False
        try:
            tokens = tokenize(text)
            self.words = {value for kind, value in tokens if kind == "string"}
            script = list(statements(tokens))
            # Body number -> times it is called, a time being how many
            # DEBPROC ran before. Read again until no new call turns up.
            times = {}
            while True:
                self._reset()
                self._run(script, times)
                found = {body: times.get(body, set()) | self.called.get(body, set())
                         for body in times.keys() | self.called.keys()}
                if found == times:
                    break
                times = found
            self._follow(self.flow, False, {}, frozenset(), set())
        except Refused:
            self._reset()
            self.unparsed = True

    def _follow(self, flow, on, procs, active, written, live=True):
        """Run `flow` from the state `on` (True, False or None for unknown).

        `procs` holds the body each procedure name has at this point. `live` is
        False inside a branch that is never taken. `written` holds the constants
        that may have been assigned by this point, and grows as the flow runs.
        """
        for event in flow:
            kind = event[0]
            if kind == "unless":
                # The operator, unless a procedure has taken its name by now.
                if event[1] not in procs:
                    on = self._follow(event[2], on, procs, active, written,
                                      live)
                    continue
                kind, event = "call", ("call", event[1], False)
            if kind == "set":
                on = event[1]
            elif kind == "draw":
                if on is True:
                    self.drawn.add(event[1])
            elif kind == "write":
                written.add(event[1])
            elif kind == "define":
                procs[event[1]] = event[2]
            elif kind == "if":
                taken = None if event[3] in written else event[3]
                ends, after = [], set(written)
                for i, branch in enumerate(event[1]):
                    entered = live and not (taken == "FAUX" and i == 0
                                            or taken == "VRAI" and i > 0)
                    inside = set(written)
                    ends.append(self._follow(
                        branch, on, procs, active, inside, entered))
                    if entered:
                        after |= inside
                written |= after
                if not event[2]:
                    ends.append(on)
                on = ends[0] if all(end is ends[0] for end in ends) else None
            elif kind == "loop":
                body, turns = event[1], event[2]
                if turns == 0:
                    continue
                # Any turn may start or stop after any of the body's settings.
                if any(value is not on
                       for value in settings(body, procs)):
                    on = None
                # A later turn starts with what earlier ones assigned: walk
                # again until a turn adds nothing or the literal count is met.
                turn = 0
                while True:
                    before = set(written)
                    self._follow(body, on, procs, active, written, live)
                    turn += 1
                    if turn == turns or written == before:
                        break
            elif kind == "call":
                name = event[1]
                if name not in procs:
                    # Not defined yet: an error, unless the name is an operator.
                    if event[2]:
                        on = None
                    continue
                if live and self._operator(name):
                    self.hiding.add(name)
                # A recursive call is new only if it starts from a new state.
                state = (name, frozenset(written), frozenset(procs))
                if state in active:
                    self.cut.add(state)
                    on = None
                    continue
                before = on
                # Sibling calls claim nothing new, so a walk is reused where
                # the recursion it cut or followed would be cut or followed
                # again.
                entry = (state[1], name, on, live, frozenset(
                    (other, id(body)) for other, body in procs.items()))
                walks = self.walked.setdefault(entry, [])
                for on, left, cut, missed in walks:
                    if cut <= active and missed.isdisjoint(active):
                        # A `DEBPROC` in the body stays in force here.
                        procs.update(left)
                        break
                else:
                    outer = self.cut, self.missed
                    self.cut, self.missed = set(), set()
                    # Assignments inside a procedure stay local to the call.
                    on = self._follow(procs[name], before, procs,
                                      active | {state}, set(written), live)
                    cut, missed = self.cut - {state}, self.missed
                    walks.append((on, dict(procs), cut, missed))
                    self.cut, self.missed = outer
                self.cut |= cut
                self.missed |= missed
                self.missed.add(state)
                # `QUIT` may leave the procedure between two settings.
                if "QUIT" in self.ops and any(
                        value is not before for value
                        in settings([event], procs)):
                    on = None
        return on

    def _literal(self, node):
        """The word an argument spells, upper-cased, or None if not literal."""
        if node[0] == "string" or (
                node[0] == "name" and self._defined(node[1]) is False):
            return ascii_upper(node[1])
        # A lone word between parentheses is that word, unless it is a call.
        if node[0] == "sequence" and len(node[1]) == 1:
            word = self._literal(node[1][0])
            if (word is not None and word not in self.later
                    and self._operator(word) not in STANDS_ALONE):
                return word
        return None

    def _effective(self, operator, arguments):
        """Read `OPTI` or `SORT` from all its arguments, those on its left too."""
        if operator == "OPTI":
            self._options(arguments)
        elif operator == "SORT" and arguments:
            form = self._literal(arguments[0])
            if form is not None:
                self.formats.add(form[:4])

    def _options(self, arguments):
        """The (keyword, value) pairs of an `OPTI`, as Machine.options reads."""
        i, planar = 0, False
        while i < len(arguments):
            word = self._literal(arguments[i])
            i += 1
            if word is None:
                # Which keyword it is, hence what follows, cannot be told.
                self.sink.append(("set", None))
                return
            key = word[:4]
            if planar and key in PLANE_FLAGS:
                self.options.add(("MODE", key))
                continue
            if key not in OPTI_VALUED:
                # The engine refuses it and reads nothing further.
                self.options.add((key, None))
                return
            if i == len(arguments):
                return
            value = self._literal(arguments[i])
            i += 1
            if key in ("SAUV", "REST"):
                if value in FILE_FORMS:
                    i += 1
                if i < len(arguments) and self._literal(arguments[i]) in FILE_FORMS:
                    i += 1
            self.options.add((key, value and value[:4]))
            if key == "NORM" and value is None:
                # Names and factors, both lists, once or twice.
                i += 1
                if (i + 1 < len(arguments)
                        and self._literal(arguments[i]) is None):
                    i += 2
            if key == "MODE":
                planar = planar or value is not None and value[:4] == "PLAN"
            elif key == "TRAC":
                # The whole word is compared, not its first four characters.
                self.sink.append(
                    ("set", None if value is None else value == "SVG"))

    def _reset(self):
        self.calls, self.ops, self.ambiguous = [], set(), set()
        self.keys, self.params, self.constants = set(), set(), set()
        self.real_keys, self.witnesses, self.hiding = set(), {}, set()
        self.options, self.formats, self.drawn = set(), set(), set()
        self.variants = set()
        # Entry state of each call walked -> what its walks left. `cut` and
        # `missed` hold the states the current walk found running or not.
        self.walked, self.cut, self.missed = {}, set(), set()

    # Scope: names surely defined per open block, and names maybe defined.
    def _defined(self, name):
        if any(name in frame for frame in self.frames):
            return True
        return None if name in self.maybe else False

    def _close(self):
        self.maybe.update(self.frames.pop())

    def _visible(self, time):
        """Procedure name -> body number, after `time` DEBPROC."""
        return {name: body for body, name in enumerate(self.names[:time])}

    def _run(self, script, times):
        self.frames, self.maybe = [set(CONSTANTS)], set()
        # Open blocks, innermost last: ("SI", None), ("SINO", None) past the
        # SINON, ("REPE", label) or ("DEBP", None). A label may be any word.
        self.made, self.procs, blocks = {}, {}, []
        self.names = [tokens[1][1] for tokens in script
                      if keyword(tokens) == "DEBP" and len(tokens) > 1]
        # `now`: the times at which the statement being read runs.
        self.called, self.now, defined = {}, {0}, 0
        # For witnesses: assignments per name, direct results, printed labels.
        self.writes, self.direct, printed = {}, {}, []
        self.labels, self.opaque = [], False
        # MESS calls read, and those whose line starts with their own literal.
        self.prints, self.leading = 0, 0
        # Events for `_follow`: the top level, and one list per `DEBPROC`.
        self.flow, self.in_body = [], False
        # Every procedure the script defines, wherever its `DEBPROC` stands.
        self.later = {tokens[1][1] for tokens in script
                      if len(tokens) > 1 and keyword(tokens) == "DEBP"}
        self.sink, outer = self.flow, []
        top_level = {name for tokens in script for name in assigned(tokens)}
        for index, tokens in enumerate(script):
            word = keyword(tokens)
            rest = Statement(tokens)
            if not word:
                self._statement(tokens, top=not blocks, printed=printed)
                continue
            rest.at = 1
            if word in ("SI", "SINO", "FINS", "REPE", "QUIT", "ITER", "FIN",
                        "DEBP", "FINP", "ARGU", "RESP"):
                self.ops.add(word)
            if word == "SI":
                condition = rest.sequence()
                self._value(condition)
                blocks.append(("SI", None))
                self.frames.append(set())
                branch = []
                while condition[0] == "sequence" and len(condition[1]) == 1:
                    condition = condition[1][0]
                constant = (condition[1] if condition[0] == "name"
                            and condition[1] in CONSTANTS else None)
                node = ["if", [branch], False, constant]
                self.sink.append(node)
                outer.append((self.sink, node))
                self.sink = branch
            elif word == "SINO":
                if not blocks or blocks[-1][0] != "SI":
                    raise Refused("SINON without SI")
                blocks[-1] = ("SINO", None)
                self._close()
                self.frames.append(set())
                node = outer[-1][1]
                self.sink = []
                node[1].append(self.sink)
                node[2] = node[2] or len(tokens) == 1
            elif word == "FINS" and not any(kind in ("SI", "SINO")
                                            for kind, _ in blocks):
                # Nothing to close: the parser passes over it.
                rest.end()
            elif word == "FINS":
                if blocks.pop()[0] not in ("SI", "SINO"):
                    raise Refused("FINSI without SI")
                self._close()
                self.sink = outer.pop()[0]
            elif word == "REPE":
                label = rest.take()[1]
                # A second turn sees what the first one assigned.
                depth = 1
                for later in script[index + 1:]:
                    inner = keyword(later)
                    depth += inner == "REPE"
                    if inner == "FIN" and later[1:] == [("name", label)]:
                        break
                    self.maybe.update(assigned(later))
                turns = None
                if rest.peek()[0] != ";":
                    count = rest.sequence()
                    self._value(count)
                    while count[0] == "sequence" and len(count[1]) == 1:
                        count = count[1][0]
                    # A real is a type error; below zero the loop never ends.
                    if count[0] == "int" and count[1].lstrip("+-").isdigit():
                        turns = int(count[1])
                blocks.append(("REPE", label))
                # Machine.repeat: the first seven letters name the counter too.
                counters = {f"&{label}", f"&{label[:7]}"}
                self.frames.append(set(counters))
                for counter in counters:
                    self._write(counter)
                body = []
                self.sink.append(("loop", body, turns))
                outer.append((self.sink, None))
                self.sink = body
            elif word == "FIN" and len(tokens) > 1:
                if not blocks or blocks.pop() != ("REPE", tokens[1][1]):
                    raise Refused("FIN closes no loop")
                self._close()
                self.sink = outer.pop()[0]
            elif word == "FIN" and not blocks:
                break
            elif word == "FIN":
                # Stops the script from a branch or loop: nothing later is sure.
                self.opaque = True
            elif word == "DEBP":
                if blocks:
                    raise Refused("DEBPROC inside a block")
                name = rest.take()[1]
                blocks.append(("DEBP", None))
                # A call may come after any top-level assignment.
                self.maybe.update(top_level - self.frames[0])
                self.frames.append(set())
                body = []
                self.sink.append(("define", name, body))
                outer.append((self.sink, None))
                self.sink, self.in_body = body, True
                # Parameters are local: their writes belong to the body.
                self._parameters(rest)
                number, defined = defined, defined + 1
                self.now = times.get(number, set())
                self.procs = self._visible(min(self.now, default=defined))
            elif word == "FINP":
                if not blocks or blocks.pop()[0] != "DEBP":
                    raise Refused("FINPROC without DEBPROC")
                while rest.peek()[0] != ";":
                    self._value(rest.operand())
                self._close()
                self.sink, self.in_body = outer.pop()[0], False
                self.now, self.procs = {defined}, self._visible(defined)
            elif word == "ARGU":
                self._parameters(rest)
            elif word == "RESP":
                while rest.peek()[0] != ";":
                    self._value(rest.operand())
            elif word not in ("QUIT", "ITER", "FIN"):
                self._statement(tokens, top=not blocks, printed=printed)
        if blocks:
            raise Refused("block never closed")
        self._witness(printed)

    def _write(self, name):
        self.writes[name] = self.writes.get(name, 0) + 1
        if name in CONSTANTS:
            self.sink.append(("write", name))

    def _witness(self, printed):
        """Keep a label only if nothing else could have produced its line."""
        if (self.opaque or self.ambiguous or "LIST" in self.ops
                or self.prints != self.leading):
            return
        for label, name, operator in printed:
            if self.labels.count(label) == 1 and self.writes.get(name) == 1:
                self.witnesses[label] = operator

    def _parameters(self, rest):
        while rest.peek()[0] != ";":
            name = rest.take()[1]
            self.frames[-1].add(name)
            self._write(name)
            kind, value = rest.peek()
            if kind in ("op", "string") and value in ("*", "/"):
                self.params.add(value)
                rest.at += 2

    def _statement(self, tokens, top, printed):
        parser = Statement(tokens)
        if any(kind == "=" for kind, _ in tokens):
            targets = []
            while parser.peek()[0] != "=":
                targets.append(parser.primary())
                # `NAME*TYPE`: the type is no object.
                if targets[-1][0] == "name" and parser.peek() == ("op", "*"):
                    parser.at += 1
                    if parser.take()[0] not in ("name", "string"):
                        raise Refused("type expected")
            parser.at += 1
            value = parser.sequence()
            parser.end()
            direct = self._direct(value[1])
            behind = self._value(value)
            if top and direct and len(targets) == 1 and targets[0][0] == "name":
                self.direct[targets[0][1]] = (direct, behind)
            for target in targets:
                if target[0] == "name":
                    self.frames[-1].add(target[1])
                    self._write(target[1])
                    self.made[target[1]] = behind
                elif target[0] == "index":
                    self._value(target)
                else:
                    raise Refused("name expected left of =")
        else:
            expression = parser.sequence()
            parser.end()
            items = expression[1]
            before = len(self.labels)
            self._values(items, instruction=True)
            if self._direct(items) != "MESS":
                return
            self.leading += 1
            if (top and len(self.labels) > before and len(items) == 3
                    and items[1][0] == "string" and items[2][0] == "name"
                    and ascii_upper(items[1][1]) == self.labels[-1]
                    and items[2][1] in self.direct):
                printed.append((self.labels[-1], items[2][1],
                                self.direct[items[2][1]]))

    def _direct(self, items):
        """The operator a whole sequence calls by its first word, or None."""
        head = self._callee(items[0])
        if head is None or head in self.procs or len(items) < 2:
            return None
        operator = self._operator(head)
        # `V = DROI ... TRAN ...;` shows the result of the last one.
        if operator and self._next(items, 1, operator) < len(items):
            return None
        return operator

    def _value(self, node):
        """Operators behind the value of an expression."""
        kind = node[0]
        if kind == "name":
            if node[1] in CONSTANTS and node[1] not in self.made:
                self.constants.add(node[1])
            return self.made.get(node[1], frozenset())
        if kind == "index":
            self._value(node[1])
            if node[2][0] == "string":
                self.keys.add(node[2][1])
            else:
                # A number token with a point or an exponent is a real key.
                if node[2][0] == "int" and set(node[2][1]) & set(".EeDd"):
                    self.real_keys.add(node[2][1])
                self._value(node[2])
        elif kind == "dotted":
            return self._value(node[1])
        elif kind == "binary":
            behind = self._value(node[2]) | self._value(node[3])
            if node[1] in WORD_INFIX:
                return self._call(node[1], [], behind)
            return behind
        elif kind == "sequence":
            return self._values(node[1], instruction=False)
        return frozenset()

    def _callee(self, node):
        """The operator or procedure an item spells, or None."""
        if node[0] == "string":
            return ascii_upper(node[1])
        if node[0] != "name":
            return None
        defined = self._defined(node[1])
        if defined is None and self._operator(node[1]):
            self.ambiguous.add(node[1])
        return node[1] if defined is False else None

    def _operator(self, name):
        name = four(name)
        # The two aliases of src/operator.blood.
        if name in ("D", "C"):
            return "DROI" if name == "D" else "CERC"
        return name if name in OPERATORS else None

    def _next(self, items, start, same=None):
        for i in range(start, len(items)):
            name = self._callee(items[i])
            operator = name and self._operator(name)
            # As Machine.next_operator: only lines and arcs chain, a
            # translation after them or another one, and `COUL` after a mesh.
            if operator and (same is None
                             or {operator, same} <= {"DROI", "CERC", "CER3"}
                             or operator == "COUL" and same in MESH_MAKERS
                             or operator == "TRAN"
                             and same in ("DROI", "CERC", "CER3", "TRAN")):
                return i
        return len(items)

    def _call(self, operator, arguments, behind):
        words = set()
        for node in arguments:
            if node[0] == "string" or (
                    node[0] == "name" and self._defined(node[1]) is False):
                words.add(four(node[1]))
        if operator in ("TRAC", "DESS"):
            self.sink.append(("draw", len(self.calls)))
        self.calls.append((operator, frozenset(words), behind))
        first_word = self._literal(arguments[0]) if arguments else None
        if first_word is not None:
            self.variants.add((operator, four(first_word)))
        if operator == "MESS":
            self.prints += 1
            first = arguments[0] if arguments else ("", "")
            words_said = ascii_upper(first[1]).split() if first[0] == "string" else []
            if words_said:
                self.labels.append(words_said[0])
            else:
                # Printed text built at run time could be any label.
                self.opaque = True
        self.ops.add(operator)
        return behind | {operator}

    def _behind(self, nodes):
        return frozenset().union(*(self._value(node) for node in nodes))

    def _values(self, items, instruction):
        head = self._callee(items[0])
        if head is not None:
            for time in self.now:
                body = self._visible(time).get(head)
                if body is not None:
                    self.called.setdefault(body, set()).add(time)
            operator = self._operator(head)
            # A body may call a procedure defined after it, but before it runs.
            forward = head in self.later and head not in self.procs
            if head in self.procs or (forward and self.in_body
                                      and not operator):
                behind = self._behind(items[1:])
                self.sink.append(("call", head, not operator))
                return behind
            # Too early at the top level is an error.
            if forward and not operator and (instruction or len(items) > 1):
                self.sink.append(("set", None))
            if operator and (len(items) > 1 or instruction
                             or operator in STANDS_ALONE):
                if operator == "OUBL" and len(items) == 2:
                    self.frames[-1].discard(items[1][1])
                    self._write(items[1][1])
                    return self._call(operator, [], frozenset())
                end = self._next(items, 1, operator)
                behind = self._behind(items[1:end])
                outer = self.sink
                if forward and self.in_body:
                    # A later procedure may replace it in another run of the body.
                    self.sink = []
                    outer.append(("unless", head, self.sink))
                # Only here is every argument of the call in view.
                self._effective(operator, items[1:end])
                behind = self._call(operator, items[1:end], behind)
                self.sink = outer
                return self._chain(items, end, [("result",)], behind)
        if len(items) == 1:
            if instruction and items[0][0] in ("name", "index"):
                # A MOT it holds may name any operator or procedure.
                self.opaque = True
                self.sink.append(("set", None))
            return self._value(items[0])
        at = self._next(items, 1)
        if at >= len(items):
            # A call to something Blood lacks, such as RELA, is still a call.
            if (head is not None and items[0][0] == "name"
                    and not self._operator(head)):
                return self._call(four(head), items[1:],
                                  self._behind(items[1:]))
            if instruction and items[0][0] in ("name", "index"):
                # A MOT held by a variable or a table may name any operator.
                self.opaque = True
                self.sink.append(("set", None))
            return self._behind(items)
        return self._chain(items, at, items[:at], self._behind(items[:at]))

    def _chain(self, items, at, left, behind):
        """Machine.chain: the operators from item `at` on, after `left`."""
        while at < len(items):
            name = self._callee(items[at])
            operator = name and self._operator(name)
            if not operator:
                break
            end = self._next(items, at + 1, operator)
            behind |= self._behind(items[at + 1:end])
            self._effective(operator, left + items[at + 1:end])
            behind = self._call(operator, items[at + 1:end], behind)
            # What this operator returns stands on the left of the next one.
            left = [("result",)]
            at = end
        return behind
