(() => {
    const root = document.body;
    if (!root) return;

    const variables = {
        reportHeaderFontSize: "--report-header-font-size",
        reportSubheaderFontSize: "--report-subheader-font-size",
        reportPanelFontSize: "--report-panel-font-size",
        reportBodyFontSize: "--report-body-font-size",
        reportSignatureFontSize: "--report-signature-font-size",
    };

    Object.entries(variables).forEach(([dataKey, property]) => {
        const value = Number.parseInt(root.dataset[dataKey], 10);
        if (Number.isFinite(value) && value >= 8 && value <= 48) {
            root.style.setProperty(property, `${value}px`);
        }
    });

    const reportPage = document.getElementById("conteudo-pdf");
    if (!reportPage) return;

    const mmToCssPixels = (millimeters) => millimeters * (96 / 25.4);

    function fitReportToSingleA4Page() {
        /*
         * A4 tem 297 mm. A area de impressao usa margens de 6 mm e reserva
         * mais 3 mm contra arredondamentos do navegador/impressora.
         */
        const printableHeight = mmToCssPixels(282);
        const naturalHeight = Math.max(
            reportPage.scrollHeight,
            reportPage.offsetHeight,
            reportPage.getBoundingClientRect().height
        );
        const scale = naturalHeight > printableHeight
            ? printableHeight / naturalHeight
            : 1;

        root.style.setProperty("--report-print-scale", scale.toFixed(4));
        reportPage.dataset.printScale = scale.toFixed(4);
    }

    const scheduleFit = () => window.requestAnimationFrame(fitReportToSingleA4Page);

    scheduleFit();
    window.addEventListener("load", scheduleFit);
    window.addEventListener("beforeprint", fitReportToSingleA4Page);

    if (document.fonts?.ready) {
        document.fonts.ready.then(scheduleFit).catch(() => {});
    }

    reportPage.querySelectorAll("img").forEach((image) => {
        if (!image.complete) image.addEventListener("load", scheduleFit, { once: true });
    });
})();
