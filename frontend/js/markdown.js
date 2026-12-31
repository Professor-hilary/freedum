
const LATEX_COMMAND_PATTERN =
    /\\(?:sum|int|frac|sqrt|prod|lim|left|right|alpha|beta|gamma|theta|pi|sigma|omega|cdot|times|infty|begin|end)\b/;

function isMathExpression(source) {
    return LATEX_COMMAND_PATTERN.test(source) || /[_^]/.test(source);
}

/**
 * Normalise common Markdown pasted from external sources.
 *
 * - Preserve intentional fenced code blocks.
 * - Correct indentation accidentally added before emphasis.
 * - Accept standalone square-bracket LaTeX display notation.
 * - Convert LaTeX bracket delimiters to dollar delimiters.
 */
export function normalizeMarkdownSource(source) {
    const lines = String(source ?? "")
        .replace(/\r\n?/g, "\n")
        .replace(/\u00a0/g, " ")
        .split("\n");

    const output = [];
    let fenceCharacter = null;
    let fenceLength = 0;

    for (let index = 0; index < lines.length; index += 1) {
        const line = lines[index];
        const trimmed = line.trim();

        const fence = line.match(/^\s{0,3}(`{3,}|~{3,})/);

        if (fence) {
            const marker = fence[1];

            if (fenceCharacter === null) {
                fenceCharacter = marker[0];
                fenceLength = marker.length;
            } else if (
                marker[0] === fenceCharacter &&
                marker.length >= fenceLength
            ) {
                fenceCharacter = null;
                fenceLength = 0;
            }

            output.push(line);
            continue;
        }

        // Never rewrite the contents of a fenced code block.
        if (fenceCharacter !== null) {
            output.push(line);
            continue;
        }

        // Accept the square-bracket display notation sometimes
        // used when copying mathematical expressions.
        if (trimmed === "[") {
            let closingIndex = index + 1;

            while (
                closingIndex < lines.length &&
                lines[closingIndex].trim() !== "]" &&
                lines[closingIndex].trim() !== ""
            ) {
                closingIndex += 1;
            }

            if (
                closingIndex < lines.length &&
                lines[closingIndex].trim() === "]"
            ) {
                const expression = lines
                    .slice(index + 1, closingIndex)
                    .map((item) => item.trim())
                    .join(" ");

                if (isMathExpression(expression)) {
                    output.push(`$$ ${expression} $$`);
                    index = closingIndex;
                    continue;
                }
            }
        }

        // Convert standalone LaTeX display delimiters into a
        // single-line representation that survives ProseMirror's
        // Markdown parse-and-serialize cycle.
        if (trimmed === "\\[" || trimmed === "\\]") {
            output.push("$$");
            continue;
        }

        // Convert inline LaTeX delimiters.
        let normalized = line
            .replace(/\\\((.+?)\\\)/g, "$$$1$$")
            .replace(/\\\[([^\n]+?)\\\]/g, "$$$$ $1 $$$$");

        // Markdown copied from external sources occasionally has
        // indentation before a complete emphasis paragraph.
        const indentedEmphasis = normalized.match(
            /^ {4,}(\*{1,2}|_{1,2})(?=\S).+\1\s*$/,
        );

        if (indentedEmphasis) {
            normalized = normalized.trimStart();
        }

        output.push(normalized);
    }

    return output.join("\n");
}

/**
 * Only intercept clipboard text when it appears to contain
 * Markdown or mathematical notation. Ordinary text remains
 * under ProseMirror's normal paste handling.
 */
export function looksLikeMarkdown(source) {
    return /(?:^\s{0,3}(?:#{1,6}\s|>\s|[-*+]\s|\d+[.)]\s|```|~~~)|^\s{4,}(?:\*{1,2}|_{1,2}).+(?:\*{1,2}|_{1,2})\s*$|\*\*|__|~~|`|!\[|\[[^\]]+\]\(|^\s*\$\$|\\\[|\\\(|\\[A-Za-z]+(?:\{|\b))/m
        .test(String(source ?? ""));
}
