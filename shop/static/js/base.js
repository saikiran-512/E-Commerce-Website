// Close the other header dropdown (<details>) whenever one is opened.
document.addEventListener('DOMContentLoaded', function () {
    var menus = document.querySelectorAll(
        '#header .account-switcher details, #header .language-switcher details'
    );

    menus.forEach(function (details) {
        details.addEventListener('toggle', function () {
            if (details.open) {
                menus.forEach(function (other) {
                    if (other !== details) {
                        other.open = false;
                    }
                });
            }
        });
    });
});