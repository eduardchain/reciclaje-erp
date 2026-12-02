/**
 * Monto de una línea de Factura de servicio (Q-87).
 *
 * El servidor calcula `round_half_up(cantidad × precio, 2)` con `Decimal`
 * (`line_amount` en services/service_invoice.py), con la cantidad cuantizada a 4
 * decimales y el precio a 8. En flotante, `Math.round(q * p * 100) / 100` se
 * equivoca un centavo en los empates a medio centavo (0,075 × 3 da 0,22499… en
 * flotante y el servidor da 0,23): el subtotal, el IVA por línea (#112 D6) y el
 * «Total a pagar» de la pantalla dejarían de coincidir con lo que se guarda.
 *
 * Por eso la cuenta va en ENTEROS, con las MISMAS escalas del servidor: la
 * cantidad en 4 decimales y el precio en 8 (la pantalla digita 2, pero la API
 * acepta 8 y el monto no debe depender de eso); el producto queda en 10^-12 y
 * HALF_UP a centavos es una división entera. BigInt para que un monto grande no
 * pierda precisión (2^53 ≈ 9×10^15).
 */
export function lineAmount(quantity: number, unitPrice: number): number {
  if (!(quantity > 0) || !(unitPrice > 0)) return 0;
  const q = BigInt(Math.round(quantity * 1e4)); // cantidad × 10^4
  const p = BigInt(Math.round(unitPrice * 1e8)); // precio × 10^8
  const product = q * p; // × 10^12
  // HALF_UP a centavos (÷ 10^10): sumar la mitad del divisor y truncar.
  const cents = (product + 5_000_000_000n) / 10_000_000_000n;
  return Number(cents) / 100;
}
