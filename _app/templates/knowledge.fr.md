# Connaissances pour l’évaluation par l’IA

Règles générales ; la configuration écrit la partie sur le build.

## Build (pas encore configuré)
- La configuration dans l’app demande le guide et écrit ici les règles du build.

## Mécaniques (vérifiées en jeu)
- **La pénalité aux résistances** dépend de l’acte **où l’on se trouve** : Acte 1 : 0, Acte 2 : −10, Acte 3 : −20 (les deux confirmés). Supposé pour la suite : −10 par acte, −60 en endgame. Le plafond est à 75 %. Le chaos n’a actuellement aucune pénalité.
- **1 Force = +2 Vie** (confirmé). Environ +12 Vie par niveau.
- **Piège d’attribut :** si un objet retiré donne de la Force, de la Dextérité ou de l’Intelligence, d’autres objets équipés peuvent devenir inutilisables. L’app le calcule et prévient.
- Chaque Charm demande un emplacement de Charm, 6 au maximum : 1 ou 2 de la ceinture, et +1 chacun grâce à la quête Medallion (Acte 2), au Notable Hunter's Talisman (dans l’arbre ou sur l’amulette), à une Rune of Liberation dans l’arme active et à un Idol of Maxarius dans l’armure. L’app les compte.

## Règles de craft 1.0
- **Transmutation** : blanc → magique (1 mod). **Augmentation** : ajoute un mod à un objet magique. S’il manque un préfixe ou un suffixe, c’est **à coup sûr** celui qui manque. Magique : au plus 1 préfixe + 1 suffixe.
- **Regal** : magique → rare (+1 mod au hasard). **Exalted** : rare +1 mod. Si tous les préfixes sont pris, c’est **à coup sûr** un suffixe (et inversement). Rare : au plus 3 + 3.
- **Alchemy** : blanc/magique → rare avec 4 mods, les anciens mods sont perdus. Seulement sur des bases avec un niveau d’objet élevé, sinon les paliers sont faibles.
- **Chaos Orb** : retire un mod au hasard et en ajoute un. Exalted et Chaos servent de **monnaie d’échange**, à utiliser avec modération pendant la campagne.
- Garder **Divine, Annulment, Fracturing, Vaal** pour l’endgame. Vaal corrompt l’objet, c’est risqué.
- **Essences** (Lesser/normal/Greater) : transforment un objet magique en rare et ajoutent un mod garanti. Ça ne marche **pas** si un mod du même groupe est déjà sur l’objet. Les essences Perfect seulement sur un objet rare. Exemples : Insulation = rés. feu, Thawing = froid, Grounding = foudre, Body = vie, Enhancement = défenses %, Sorcery = Spell Damage (bâton 38–43 % more).
- **Artificer's Orb** : châsses pour arme/bâton/armure (armes à deux mains et plastron 2 chacun, casque/gants/bottes 1 chacun). Les **runes** ne se récupèrent pas, on peut seulement les remplacer.
  - Lesser Desert/Glacial/Storm : armure +10 % feu/froid/foudre (Storm sans « Lesser » : +14 %).
  - Lesser Body : +30 Vie sur une armure.
  - Lesser/normal Iron : bâton +25/+40 % Spell Damage.
- **Matériaux du château** (depuis 1.0.0c : Sanguar Resin = arme, Sanguar Thread = armure/ceinture, Sanguar Oil = bague/amulette ; avant, Crimson Copper/Leather/Silver) : améliorent le palier d’un mod au choix, au Reforging Bench. Seulement jusqu’au **niveau d’objet 35**. Ensuite, l’objet est **fractured**, et **un seul matériau du château par objet** est possible.
- **Gnawed Jawbone/Rib/Collarbone** (arme/armure/bijoux et ceinture) : Desecration sur des objets rares jusqu’au niveau d’objet 64. Au **Well of Souls**, on choisit **1 mod sur 3**. Il faut une place libre, sinon un mod au hasard est remplacé. Un objet ne peut avoir qu’un seul mod desecrated.
- Qualité : les Whetstones seulement pour les armes d’attaque. Garder les Armourer's Scraps pour l’endgame. **Recycler** les objets avec **des châsses ou de la qualité** au lieu de les vendre, cela donne des Shards.
- Les marchands changent leur stock quand on gagne un niveau. Les regex du guide pour les marchands sont dans les recherches.

## Patchs
- Ce qui a changé depuis 1.0.0 est dans patch-status.md (l’app envoie ce fichier avec chaque question).

## Préférences du joueur
- Veut des verdicts courts et clairs. Décide parfois autrement que conseillé, c’est normal.
- Ne dire que quelques mots des objets blancs et de ceux qui ne vont pas avec le build.
