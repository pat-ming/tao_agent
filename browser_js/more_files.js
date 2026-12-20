// Shows the next 25 rows of a folder in Canvas's Files tab. The one thing the study helper ever clicks: Canvas keeps
// the page number out of the address, so there's no other way there. It only loads more of the list.
const button = [...document.querySelectorAll("[data-testid='files-pagination'] button")].pop();
if (!button || button.disabled || !/next page/i.test(button.innerText)) return false;
button.click();
return true;
