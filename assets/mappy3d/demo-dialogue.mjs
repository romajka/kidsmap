const SAY = {
  hello: { az: 'Salam! Mən Mappy!', ru: 'Привет! Я Маппи!', en: 'Hi! I’m Mappy!' },
  hooray: { az: 'Yaşasın!', ru: 'Ура!', en: 'Hooray!' },
  hop: { az: 'Hoppa!', ru: 'Опа!', en: 'Whee!' },
  play: { az: 'Gəl oynayaq!', ru: 'Давай поиграем!', en: 'Let’s play!' },
  oops: { az: 'Oy!', ru: 'Ой!', en: 'Oh!' },
  hug: { az: 'Qucaqlaşaq!', ru: 'Обнимашки!', en: 'Hugs!' },
  map: { az: 'Xəritəyə bax!', ru: 'Загляни на карту!', en: 'Check the map!' },
  tickle: { az: 'Qıdığım gəlir!', ru: 'Щекотно!', en: 'That tickles!' },
  zzz: { az: 'Zzz…', ru: 'Zzz…', en: 'Zzz…' },
  like: { az: 'Xoşuma gəlir!', ru: 'Мне нравится!', en: 'I like that!' },
  nose: { az: 'Burnum!', ru: 'Мой нос!', en: 'My nose!' },
  five: { az: 'Beş ver!', ru: 'Дай пять!', en: 'High five!' },
};

export function demoDialogue(language) {
  return Object.fromEntries(Object.entries(SAY).map(([key, copy]) => [key, copy[language] || copy.az]));
}
