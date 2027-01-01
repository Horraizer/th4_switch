"""Batch only consecutive plain register stack accesses in the private output."""
import re
import stack10

# Consume alternating comment and statement lines. Labels, preprocessor
# directives, ESP operands, hooks and memory operands break a run. A
# direct call is eligible only as the last word pushed (the return PC).
PUSH = r"\t// [0-9A-F]{8} push [^\n]+\n" + stack10.PUSH.pattern + "\n"
POP = r"\t// [0-9A-F]{8} pop \w+\n" + stack10.POP.pattern + "\n"
CALL = r"\t// [0-9A-F]{8} call [^\n]+\n" + stack10.CALL.pattern + "\n"
RUN = re.compile(r"^(?:(?P<push>(?:" + PUSH + ")+)(?:" + CALL + ")?|(?P<pop>(?:" + POP + "){2,}))", re.M)
HEADER = '#include "stack10.h"'
MARK = "// stack group 21"


def batch(lines, stores):
    args = []
    after = ""
    for statement in lines[1::2]:
        if stores:
            call = stack10.CALL.fullmatch(statement)
            if call is not None:
                if statement != lines[-1]:
                    raise ValueError("Non-terminal stack call")
                args.append(call[1])
                after = "\n\t\t" + call[2]
            else:
                args.append(stack10.PUSH.fullmatch(statement)[1])
        else:
            args.append(stack10.POP.fullmatch(statement)[1])
    n = len(args)
    if stores:
        return f"\t\tthps::stack::Push<{n}>(ctx, base, " + ", ".join(reversed(args)) + ");" + after
    assignments = "".join(f"\n\t\t{dst} = w.data[{i}];" for i, dst in enumerate(args))
    return f"\t\tauto w = thps::stack::Pop<{n}>(ctx, base);" + assignments


def pack(text):
    if MARK in text:
        raise ValueError("Use the unbatched input")
    def merge(m):
        lines = m[0].splitlines()
        # Two-word batches add code and can cost more than direct access.
        if len(lines) < 6:
            return m[0]
        parts = []
        while lines:
            # Leave one plain word before a four-word group for five.
            if len(lines) == 10:
                parts.extend(line + "\n" for line in lines[:2])
                lines = lines[2:]
            end = 6 if len(lines) == 12 else 8
            body = batch(lines[:end], m["push"] is not None)
            parts.append("\t{ " + MARK + "\n" + body + "\n\t}\n")
            lines = lines[end:]
        return "".join(parts)

    # Leave explicitly guarded reference groups available for diagnostics.
    chunks = []
    start = 0
    for match in stack10.GROUP.finditer(text):
        chunks.append(RUN.sub(merge, text[start:match.start()]))
        chunks.append(match[0])
        start = match.end()
    chunks.append(RUN.sub(merge, text[start:]))
    result = "".join(chunks)
    if MARK in result and HEADER not in result:
        result = HEADER + "\n" + result
    return result
