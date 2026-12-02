import { test } from "node:test";
import assert from "node:assert/strict";
import { subtotal, frete, total } from "../src/pedido.js";

const itens = [
  { preco: 50, quantidade: 2 },
  { preco: 30, quantidade: 1 },
];

test("subtotal soma preco vezes quantidade", () => {
  assert.equal(subtotal(itens), 130);
});

test("frete gratis acima de 200", () => {
  assert.equal(frete(250), 0);
});

test("frete cobrado ate 200", () => {
  assert.equal(frete(130), 19.9);
});

test("total inclui frete", () => {
  assert.equal(total(itens), 149.9);
});
