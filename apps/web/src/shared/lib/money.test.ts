import { describe, expect, it } from 'vitest';
import { addDecimal, compareDecimal, formatDecimal, isNegative, isValidDecimal, normalizeDecimalInput, roundDecimal, sumDecimals } from './money';

describe('normalizeDecimalInput', () => {
  it('acepta coma o punto como decimal', () => {
    expect(normalizeDecimalInput('1234,5')).toBe('1234.5');
    expect(normalizeDecimalInput('1234.50')).toBe('1234.50');
  });
  it('ignora espacios', () => {
    expect(normalizeDecimalInput(' 1 234,50 ')).toBe('1234.50');
  });
  it('rechaza más de un separador, letras y vacío', () => {
    expect(normalizeDecimalInput('1.234,50')).toBeNull();
    expect(normalizeDecimalInput('12a')).toBeNull();
    expect(normalizeDecimalInput('')).toBeNull();
    expect(normalizeDecimalInput('1,')).toBeNull();
  });
  it('el signo solo se admite si se permite', () => {
    expect(normalizeDecimalInput('-5')).toBeNull();
    expect(normalizeDecimalInput('-5,5', { allowNegative: true })).toBe('-5.5');
  });
});

describe('aritmética decimal exacta', () => {
  it('redondea sin errores de coma flotante', () => {
    expect(roundDecimal('1.005', 2)).toBe('1.01');
    expect(roundDecimal('2.5', 0)).toBe('3');
    expect(roundDecimal('10', 2)).toBe('10.00');
  });
  it('suma sin perder precisión', () => {
    expect(addDecimal('0.1', '0.2')).toBe('0.3');
    expect(sumDecimals(['0.1', '0.2', '0.3'])).toBe('0.6');
  });
  it('compara y detecta negativos', () => {
    expect(compareDecimal('1.10', '1.1')).toBe(0);
    expect(compareDecimal('2', '10')).toBe(-1);
    expect(isNegative('-0.01')).toBe(true);
    expect(isValidDecimal('12.50')).toBe(true);
    expect(isValidDecimal('12,50')).toBe(false);
  });
});

describe('formatDecimal', () => {
  it('formatea según el locale con los decimales pedidos', () => {
    expect(formatDecimal('12345.678', 'es-ES', 2)).toBe('12.345,68');
    expect(formatDecimal('12345.678', 'en-US', 2)).toBe('12,345.68');
  });
  it('no pierde precisión con cifras grandes (no pasa por number)', () => {
    expect(formatDecimal('12345678901234567.89', 'en-US', 2)).toBe('12,345,678,901,234,567.89');
  });
  it('usa el signo menos tipográfico', () => {
    expect(formatDecimal('-5', 'en-US', 2)).toBe('−5.00');
  });
});
