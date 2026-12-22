# Conocimientos para la valoración con IA

Reglas generales; la configuración escribe la sección de la build.

## Build (aún sin configurar)
- La configuración de la app pide la guía y escribe aquí las reglas de la build.

## Mecánicas (comprobadas en el juego)
- **La penalización de resistencias** depende del acto **en el que estás ahora**: Acto 1: 0, Acto 2: −10, Acto 3: −20 (ambas confirmadas). A partir de ahí se supone: −10 por acto, −60 en el endgame. El tope es del 75 %. El caos no tiene penalización por ahora.
- **1 Fuerza = +2 Vida** (confirmado). Unos +12 de vida por subida de nivel.
- **Trampa de atributos:** si un objeto que te quitas da Fuerza, Destreza o Inteligencia, otros objetos equipados pueden quedar inutilizables. La app lo calcula y avisa.
- Cada Charm necesita un espacio de Charm, 6 como máximo: 1 o 2 del cinturón y +1 por cada uno de estos: la misión Medallion (Acto 2), el Notable Hunter's Talisman (en el árbol o en el amuleto), una Rune of Liberation en el arma activa y un Idol of Maxarius en la armadura corporal. La app los cuenta.

## Reglas de crafteo 1.0
- **Transmutation**: blanco → mágico (1 mod). **Augmentation**: añade un mod a un objeto mágico. Si falta el prefijo o el sufijo, sale **garantizado** el que falta. Mágico: como máximo 1 prefijo + 1 sufijo.
- **Regal**: mágico → raro (+1 mod al azar). **Exalted**: raro +1 mod. Si todos los prefijos están ocupados, sale un sufijo **garantizado** (y al revés). Raro: como máximo 3 + 3.
- **Alchemy**: blanco/mágico → raro con 4 mods, los mods anteriores se pierden. Solo en bases con nivel de objeto alto; si no, solo salen grados flojos.
- **Chaos Orb**: quita un mod al azar y añade otro. Exalted y Chaos son **moneda de intercambio**, úsalos con moderación en la campaña.
- Guarda **Divine, Annulment, Fracturing, Vaal** para el endgame. Vaal corrompe el objeto y es arriesgado.
- **Esencias** (Lesser/normal/Greater): convierten un objeto mágico en raro y añaden un mod garantizado. **No** funcionan si el objeto ya tiene un mod del mismo grupo. Las esencias Perfect solo en objetos raros. Ejemplos: Insulation = res. al fuego, Thawing = hielo, Grounding = rayo, Body = vida, Enhancement = defensas %, Sorcery = Spell Damage (báculo 38–43 % more).
- **Artificer's Orb**: engarces para arma/báculo/armadura (armas a dos manos y armadura corporal 2 cada una, casco/guantes/botas 1 cada uno). Las **runas** no se pueden sacar, solo sustituir.
  - Lesser Desert/Glacial/Storm: armadura +10 % fuego/hielo/rayo (Storm sin «Lesser»: +14 %).
  - Lesser Body: +30 Vida en armaduras.
  - Lesser/normal Iron: báculo +25/+40 % Spell Damage.
- **Materiales del castillo** (desde 1.0.0c: Sanguar Resin = arma, Sanguar Thread = armadura/cinturón, Sanguar Oil = anillo/amuleto; antes Crimson Copper/Leather/Silver): suben el grado de un mod que tú eliges, en el Reforging Bench. Solo hasta **nivel de objeto 35**. Después el objeto queda **fractured**, y solo se puede usar **un material del castillo por objeto**.
- **Gnawed Jawbone/Rib/Collarbone** (arma/armadura/joyería y cinturón): Desecration en objetos raros hasta nivel de objeto 64. En el **Well of Souls** eliges **1 de 3** mods. Hace falta un hueco libre; si no, se sustituye un mod al azar. Un objeto solo puede tener un mod desecrated.
- Calidad: las Whetstones solo para armas de ataque. Guarda los Armourer's Scraps para el endgame. **Recicla** los objetos con **engarces o calidad** en lugar de venderlos, así consigues Shards.
- Los vendedores cambian su oferta cuando subes de nivel. Las regex de la guía para vendedores están en las búsquedas.

## Parches
- Lo que ha cambiado desde 1.0.0 está en patch-status.md (la app envía el archivo con cada pregunta).

## Preferencias del jugador
- Quiere veredictos cortos y claros. A veces decide algo distinto de lo recomendado, y está bien.
- Despacha en pocas palabras los objetos blancos y los que no encajan con la build.
