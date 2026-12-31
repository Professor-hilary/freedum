
const LATEX_COMMAND_PATTERN =
    /\\(?:sum|int|frac|sqrt|prod|lim|left|right|alpha|beta|gamma|theta|pi|sigma|omega|cdot|times|infty|begin|end|partial|nabla|mathbb|mathbf|text|overline|hat|log|exp)\b/;

function isMathExpression(source) {
    return (
        LATEX_COMMAND_PATTERN.test(source) ||
        /[_^]/.test(source) ||
        /\b[A-Za-z]\s*=/.test(source)
    );
}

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

        if (fenceCharacter !== null) {
            output.push(line);
            continue;
        }

        // Normalize standalone square-bracket math blocks.
        if (trimmed === "[" || trimmed === "\\[") {
            const closing = trimmed === "[" ? "]" : "\\]";
            let closingIndex = index + 1;

            while (
                closingIndex < lines.length &&
                lines[closingIndex].trim() !== closing
            ) {
                closingIndex += 1;
            }

            if (closingIndex < lines.length) {
                const expression = lines
                    .slice(index + 1, closingIndex)
                    .join(" ")
                    .trim();

                if (isMathExpression(expression)) {
                    output.push(`$$ ${expression} $$`);
                    index = closingIndex;
                    continue;
                }
            }
        }

        // Normalize inline LaTeX delimiters.
        let normalized = line
            .replace(/\\\((.+?)\\\)/g, (_, expression) =>
                `$${expression}$`,
            )
            .replace(/\\\[([^\n]+?)\\\]/g, (_, expression) =>
                `$$ ${expression} $$`,
            );

        // Remove accidental indentation before emphasis paragraphs.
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

export function looksLikeMarkdown(source) {
    return /(?:^\s{0,3}(?:#{1,6}\s|>\s|[-*+]\s|\d+[.)]\s|```|~~~)|^\s{4,}(?:\*{1,2}|_{1,2}).+(?:\*{1,2}|_{1,2})\s*$|\*\*|__|~~|`|!\[|\[[^\]]+\]\(|^\s*\$\$|^\s*\\\[|\\\(|\\[A-Za-z]+(?:\{|\b))/m
        .test(String(source ?? ""));
}
