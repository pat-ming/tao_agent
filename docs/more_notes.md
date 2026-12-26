extra ideas:
- an email (gmail or outlook) scanner that filters through emails. (canvas notifs are pretty important too) [TODO LATER]
- syllabus ingestion (should be already integrated into the canvas concept trees, but we should consider having a specific section in the memory for the syllabi for easy lookups)
- study material generator (flashcards, practice exams, etc.)
- make tao speak like a college student to make it more personable
    - in addition have a profanity option for mentally conscious students
- work focus mode 
    - track if the student's actually working or not? play pipe clang audio effect if student is idle for too long. Let the goose bring out a metal pipe, and drop it. The audio should play when the pipe hits right above the application taskbar.  
    - timers, task list, for locked in mode.
    - blocked websites (classic ones like instagram, youtube, tiktok, etc.) The goose will fly over, start flapping his wings (and honking), and close the tab.
    - extra locked-in mode
        - quite physically is locked out of non-study tabs. Of course, this can be turned on and off by the user
- Petting animation. Hold cursor over Tao and start petting it (moving cursor around, not clikcing) and it will have some cute animation play. 
- important date list.
- auto-skill builder for student specific stuff. (Basically, there's already a skills tab in the UI right? We should make it so that when the student goes to the skills tab, they'll be prompted to give a description of a skill, then Tao autoformalizes it into a proper skill.)

more considerations:
- generalized skills for 2d diagrams on screen. From a previous conversation with Claude, here's some relevant descriptions:

"
Me: Let's first discuss how to generate diagrams without incurring incredible token use

Claude: Diagrams don't have to be expensive, because the model never needs to draw or look at a picture. It writes a short text description, and code on your Mac does the drawing for free.

Four ways to get a diagram, cheapest first
How	What the model writes	Cost per diagram	Good for
Your course slides	"page 4 of Lecture 12"	Nothing extra	Whatever your professor already drew
A built-in picture library	"animal cell, highlight mitochondria"	About 20 tokens	Biology's standard pictures: cell, mitosis, DNA replication, the heart
A typed recipe	A graph's formula, a molecule's formula, a list of forces	15–100 tokens, well under a tenth of a cent	Math, physics, chemistry
The model draws it freehand	The whole drawing as SVG code	500–2,000 tokens, about 1–2 cents, plus 5–15 seconds	Anything that fits nothing else
A full lesson already costs a few cents, so the first three rows barely change the bill. Only the last one costs real money, and I'd cap it at one per lesson.

What the recipes would be
Graphs: a formula and a range. Covers math, physics motion graphs, and chemistry energy diagrams.
Boxes and arrows: a list of items and the links between them. Covers biology pathways, cycles and process flows.
Molecules: the standard one-line text formula for a structure (SMILES), drawn by a small bundled library.
Forces and vectors: an object plus arrows with angles and labels. Covers most intro physics.
Circuits and ray diagrams: later, if you want them.
Why this also suits the goose
Tao creates every part of these drawings, so he knows where each arrow, label and box is. He can point at "the normal force" or "the mitochondria" exactly, the same way he points at a step now.

The limits
Wrong recipes: the model can write a wrong molecule or force. Code can check that a recipe is valid, but not that it's the right one.
Biology: the library has to be built or collected picture by picture, with its parts labelled. Freely licensed ones exist, but that's hand work.
Chemistry mechanisms: curved electron-pushing arrows fit no recipe. That would stay freehand or come from your slides.
I'd start with graphs and boxes-and-arrows, since those two cover the most ground across all four subjects, then molecules, then forces.

Which subject do you most want working first?

Me: by diagram i was imagining like for example orgo shorthand molecules with lines and stuff.

The thing is since we aim to ship for students we have to cover a lot of ground. Let's stick to STEM for now. 

So we have:
- bio (cell diagrams)
- chem (experiment diagrams or molecule diagrams (like lewis structures) or organic molecules (shorthand drawings) that can show reaction mechanisms
- physics (experimetnal/physical setups or problem description setups with diagrams of the environment)
- math (maybe graphs 2d or 3d)
- cs (visualizations of famous or well known data structures and algorithms?)

Claude: Orgo skeletal structures are the easy case: the one-line molecule formula (SMILES) I mentioned is the standard input for drawing exactly those zigzag line structures. Everything on your list is doable cheaply, with a few hard spots.

Your list, mapped to how each would be drawn
Subject	Diagram	What the model writes	How hard to build
Chem	Skeletal (line) structures	One line per molecule	Easy: a bundled library draws them
Chem	Lewis structures	The same line	Medium: same layout, drawn with every atom, lone pairs and charges
Chem	Reaction mechanisms	Molecules for each stage, plus "arrow from atom 3 to atom 7"	Hard
Chem	Lab setups	A list of equipment and how it's connected	Medium: needs a kit of drawn parts (flask, burette, condenser)
Physics	Problem setups	A scene: "30° incline, block, pulley, hanging mass", plus forces	Medium: a kit of parts covers most intro problems
Physics	Circuits, ray diagrams	A list of components, or lenses and objects	Medium, one kit each
Math	2D graphs	A formula and a range	Easy
Math	3D graphs	A formula and a range	Medium: needs a 3D drawing library, and you can drag to rotate
CS	Data structures and algorithms	The algorithm's name and the input	Easy per algorithm
Bio	Cells and anatomy	A picture's name and the parts to highlight	Hand work: each picture has to be collected and labelled
Bio	Pathways and cycles	A list of boxes and arrows	Easy
All of these cost well under a tenth of a cent per diagram. Freehand drawing by the model stays as the fallback for anything that fits no row, at 1–2 cents each.

Three things worth knowing
CS is the best fit of all. For well-known algorithms, Tao's code would run the real algorithm on the input and show each state, so the steps can't be wrong. Each state becomes one lesson step, and the goose points at the element being compared or moved. It needs a library of about 25 classics: sorts, binary search, tree and graph traversals, heaps, hash tables, dynamic programming tables.
Mechanisms are the riskiest. Since Tao draws the molecule, he knows where every atom is, so curved arrows can be placed exactly. The risk is the model naming the wrong atom, which would make a wrong mechanism look authoritative. I'd build it last in chemistry and test it against textbook mechanisms before trusting it.
Physics setups vary the most. A kit handles inclines, pulleys, springs, projectiles, pendulums and collisions. Unusual setups fall back to freehand.
Order I'd build in
A figure slot on the board whose parts the goose can point at. Everything else plugs into it.
2D graphs and boxes-and-arrows.
Skeletal and Lewis structures.
CS, starting with about 8 algorithms.
The physics kit.
3D graphs, mechanisms, lab setups, and the bio picture library.
Does that order match what your friends would use first, or should a subject move up?

Me: That sounds good, one more thing though. we shouldn't be building around specific cases because that doesn't generalize well, instead we should be building the skills and let those generalize right? But, I think that's roughly what you're describing right now

Partly. About half of what I described was general, and the other half was building around cases: the 25-algorithm library, the physics parts kit and the bio picture library. You're right that those don't generalize, so here is the version without them.

A small drawing vocabulary instead of cases
Tao would get five general kinds of figure, plus one layer that works on all of them:

Plot: formulas and ranges, in 2D or 3D.
Network: items and the links between them, laid out automatically. This covers pathways, cycles, trees, linked lists, graphs and flowcharts.
Grid: cells with values. This covers arrays, matrices, hash tables, dynamic programming tables and Punnett squares.
Molecule: the one-line formula, drawn as a skeletal or Lewis structure.
Scene: simple shapes on a canvas, such as lines, boxes, circles, arcs, springs and labels. This covers physics setups, lab equipment and schematic cells.
Marks, on any of them: arrows, curved arrows, highlights and labels attached to named parts. A force arrow, a mechanism arrow and "look here" are all the same thing.
A figure can also change from one lesson step to the next. That gives algorithm walkthroughs without an algorithm library: the model writes each state itself.

Where the subject knowledge goes
It goes into skill files, which Tao already has and you can already edit on the Skills page. "How to draw a free-body diagram" or "how to show a mechanism" would be written instructions that use the vocabulary. Adding a subject means writing a skill, not code, and students could add their own.

What that costs you
Tokens: a scene of 15 shapes is roughly 200–400 tokens, still under half a cent. That's more than a case-specific recipe but far less than freehand drawing code.
Mistakes: the model now writes algorithm steps and places shapes itself, so it can get them wrong. A built-in algorithm library couldn't.
Looks: a cell made of ovals and labels is a schematic, not a textbook illustration.
I'd build the vocabulary first and add a specialized piece only where testing shows the general one fails. The likeliest candidates are realistic biology pictures and long algorithm traces.
"


- evaluating harness of the agent. 
- Summarizing context and porting to Claude or CodeX for harder tasks (at user's discretion, so user would be like "can you send this over to claude?") (this would be a skill)

Claude suggestions:
- Friend's sprites ("Sam is locked in for 1h24") (enable friend sharing permissions option in settings) [TODO LATER]
- Duolingo style streaks and guilt [TODO LATER]
- Make Tao likeable
    - Sprite reactions. Homework completion?
    - Time of day behavior. At 10 PM in whoever's time zone Tao gets out a pillow and blanket and sleeps on the ground. 
    - seasonal skin updates. Halloween, Christmas, etc.



Alpha testing: [TODO LATER]
- Feedback button.
- Updates. 
- Crash reports. 
- Privacy promise
- Maintain academic integrity and respect school rules
- Well-tempered humor. 

