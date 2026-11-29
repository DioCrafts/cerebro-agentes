import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterEach } from "vitest";

import { olvidarDeshacer } from "../ui/deshacer";

afterEach(() => {
  cleanup();
  // An operation left waiting for its «Deshacer» must not run in the next test.
  olvidarDeshacer();
});
