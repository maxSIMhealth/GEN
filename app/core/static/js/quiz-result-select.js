const resultsSelect = document.getElementById("results_select");
const currentResultValue = new URLSearchParams(window.location.search).get("student");
for (let option of resultsSelect.options) {
    if (option.value === currentResultValue) {
        option.selected = true;
    }
}
// Shows the selected student's results: ?student=<id>, with the value URL-encoded.
resultsSelect.addEventListener("change", function () {
    const params = new URLSearchParams({ student: this.value });
    window.location.search = params.toString();
});
