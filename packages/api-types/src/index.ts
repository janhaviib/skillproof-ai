// Shapes of the API, generated from its OpenAPI schema (see ../package.json).
import type { components, paths } from "./schema";

export type { components, paths };
export type Schemas = components["schemas"];
export type Schema<Name extends keyof Schemas> = Schemas[Name];
