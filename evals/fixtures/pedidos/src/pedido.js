export function subtotal(itens) {
  return itens.reduce((total, item) => total + item.preco * item.quantidade, 0);
}

export function frete(subtotalPedido) {
  if (subtotalPedido > 200) {
    return 0;
  }
  return 19.9;
}

export function total(itens) {
  const valor = subtotal(itens);
  return Math.round((valor + frete(valor)) * 100) / 100;
}
