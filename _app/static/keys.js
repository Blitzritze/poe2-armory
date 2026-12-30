'use strict';
// Keys as they are printed on a keyboard of the language you use. What is stored keeps its name: the overlay calls them “Control+PageUp” (Electron),
// the settings of the game “Ctrl+Page Up” (game_keys.py). Used in the browser and in the overlay program (Node).
function keyShown(key, between = '+') {
  const { L } = typeof module !== 'undefined' ? require('./language.js') : Language;
  const names = {
    control: L('Ctrl'), ctrl: L('Ctrl'), shift: L('Shift'), space: L('Space'), escape: L('Esc'), esc: L('Esc'), enter: L('Enter'), return: L('Enter'), backspace: L('Backspace'),
    capslock: L('Caps Lock'), numlock: L('Num Lock'), scrolllock: L('Scroll Lock'), pause: L('Pause'), insert: L('Ins'), delete: L('Del'), home: L('Home'), end: L('End'),
    pageup: L('Page Up'), pagedown: L('Page Down'), left: '←', up: '↑', right: '→', down: '↓',
    plus: '+', numadd: 'Num +', numsub: 'Num -', nummult: 'Num *', numdiv: 'Num /', numdec: L('Num .'),
  };
  return key.split('+').map(k => {
    const [, kind, n] = k.match(/^(Num|Mouse) ?(\d)$/) || [];
    return names[k.replace(/ /g, '').toLowerCase()] ?? (kind === 'Mouse' ? L`Mouse ${n}` : kind ? `Num ${n}` : k);
  }).join(between);
}
if (typeof module !== 'undefined') module.exports = { keyShown };
