'use strict';
// Questions and messages in the look of the app. Those of the browser do not fit the design, and the overlay window
// cannot ask for text at all (Electron has no prompt()).
//   await askYesNo(text, yes, no)   true, false or null (Esc or a click next to it)
//   await askText(text, value)      the text or null. A number as value asks for a number
//   showMessage(text)

const openDialog = ({ text, yes, no, value }) => new Promise(done => {
  const d = document.createElement('dialog'), asksText = value !== undefined;
  d.className = 'ask';
  // The first button of the form is the one for Enter
  d.innerHTML = `<form method="dialog" class="window"><p></p>${asksText ? '<input type="text">' : ''}
    <div class="button-group"><button class="button gold" value="yes"></button>${no ? '<button class="button" value="no"></button>' : ''}</div></form>`;
  d.querySelector('p').textContent = text;
  d.querySelector('[value="yes"]').textContent = yes;
  if (no) d.querySelector('[value="no"]').textContent = no;
  const input = d.querySelector('input');
  if (input) {
    if (typeof value === 'number') { input.type = 'number'; input.min = 0; }
    input.value = value;
  }
  d.addEventListener('keydown', e => { if (e.key === 'Escape') e.stopPropagation(); });  // only closes the dialog, not the overlay
  d.addEventListener('mousedown', e => { if (e.target === d) d.close(''); });
  d.addEventListener('close', () => {
    d.remove();
    done(asksText ? (d.returnValue === 'yes' ? input.value : null) : d.returnValue === 'yes' ? true : d.returnValue === 'no' ? false : null);
  });
  document.body.append(d);
  d.showModal();
  if (input) input.select(); else d.querySelector('[value="yes"]').focus();
});
const askYesNo = (text, yes, no = L('Cancel')) => openDialog({ text, yes, no });
const askText = (text, value = '') => openDialog({ text, value, yes: L('OK'), no: L('Cancel') });
const showMessage = text => openDialog({ text, yes: L('OK') });
