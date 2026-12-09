// syntax colors for code blocks + the challenge editor, everything else on the site is htmx

// the editor is a see-through textarea on top of a colored copy of the same code
function paintEditor(editor) {
    const input = editor.querySelector("textarea");
    const layer = editor.querySelector("pre");
    // the extra newline keeps the colored copy as tall as the textarea when the code ends on a blank line
    layer.firstElementChild.innerHTML = hljs.highlight(input.value + "\n", { language: "python" }).value;
    layer.scrollTop = input.scrollTop;
    layer.scrollLeft = input.scrollLeft;
    editor.classList.add("painted");
}

// runs on page load and on everything htmx swaps in
htmx.onLoad((element) => {
    element.querySelectorAll("pre code[class*='language-']").forEach((block) => {
        if (!block.dataset.highlighted) hljs.highlightElement(block);
    });
    element.querySelectorAll(".code-editor").forEach(paintEditor);
});

document.addEventListener("input", (event) => {
    const editor = event.target.closest(".code-editor");
    if (editor) paintEditor(editor);
});

// keep the colored copy lined up when the textarea scrolls
document.addEventListener("scroll", (event) => {
    if (!event.target.matches || !event.target.matches(".code-editor textarea")) return;
    const layer = event.target.previousElementSibling;
    layer.scrollTop = event.target.scrollTop;
    layer.scrollLeft = event.target.scrollLeft;
}, true);

// tab types 4 spaces in the editor instead of jumping to the next button
document.addEventListener("keydown", (event) => {
    if (event.key !== "Tab" || !event.target.matches(".code-editor textarea")) return;
    event.preventDefault();
    event.target.setRangeText("    ", event.target.selectionStart, event.target.selectionEnd, "end");
    paintEditor(event.target.closest(".code-editor"));
});
