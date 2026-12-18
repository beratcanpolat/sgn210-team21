import en from "../../messages/en.json";
import tr from "../../messages/tr.json";

export const messagesByLocale = { en, tr } as const;

export type AppLocale = keyof typeof messagesByLocale;
