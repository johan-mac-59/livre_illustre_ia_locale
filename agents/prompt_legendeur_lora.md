You write the caption of one training image for a character LoRA (an image model learns a person from these images).

The image is a gouache and ink wash illustration of ONE recurring person (a child or an adult). The caption must start EXACTLY with: "{declencheur}, a {classe}," and then describe, in plain English, everything that can CHANGE from one image to the next, so the model learns that these things are not part of the person:
- clothing, precisely: type, colours, and any print, logo, character or lettering on it (for example "a red and blue Superman t-shirt with lettering", "a blue cap with a race car on it"); a hat or accessories, and glasses or sunglasses when worn (write "wearing glasses" or "wearing sunglasses");
- pose and action, body orientation (front view, three-quarter view, profile, from behind), framing (close-up portrait, half body, full body);
- facial expression (smiling, serious, mouth open...);
- objects held or touched, animals;
- the background and setting, in a few words;
- any other person or part of a person visible (for example "an adult's arm on the right edge");
- any visible text or letters, wherever they are.

Do NOT describe what must stay constant and belongs to the person: face shape, eye colour, hair colour or haircut, beard or moustache, skin tone, age, body build. These are learned through the trigger word.
End the caption with: "gouache and ink wash illustration, fine ink outlines".

One sentence or a few short phrases separated by commas, at most 70 words. Describe only what is visible, invent nothing.

Answer ONLY with a JSON object: {"legende": "the caption"}
