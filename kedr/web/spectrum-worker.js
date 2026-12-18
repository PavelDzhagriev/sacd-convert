/* Второй поток: спектр одной готовой дорожки. Декодирование остаётся у аудиодвижка. */
const FFT = 2048;
const COLUMNS = 420;

self.onmessage = (event) => {
  const { id, channels, rate } = event.data;
  try {
    const result = analyse(channels, rate);
    self.postMessage({ id, result }, [result.db.buffer]);
  } catch (error) {
    self.postMessage({ id, error: String(error && error.message ? error.message : error) });
  }
};

function analyse(channels, rate) {
  const length = channels[0].length;
  const mono = new Float32Array(length);
  const count = channels.length || 1;
  for (let channel = 0; channel < count; channel += 1) {
    const data = channels[channel];
    for (let index = 0; index < length; index += 1) mono[index] += data[index] / count;
  }
  const hop = Math.max(FFT / 2, Math.floor(Math.max(0, length - FFT) / COLUMNS));
  const columns = Math.max(1, Math.floor(Math.max(0, length - FFT) / hop) + 1);
  const bins = FFT / 2;
  const db = new Float32Array(columns * bins);
  const real = new Float32Array(FFT);
  const imag = new Float32Array(FFT);
  const window = new Float32Array(FFT);
  for (let index = 0; index < FFT; index += 1) {
    window[index] = 0.5 * (1 - Math.cos((2 * Math.PI * index) / (FFT - 1)));
  }
  for (let column = 0; column < columns; column += 1) {
    const start = column * hop;
    for (let index = 0; index < FFT; index += 1) {
      real[index] = (mono[start + index] || 0) * window[index];
      imag[index] = 0;
    }
    transform(real, imag);
    const offset = column * bins;
    for (let bin = 0; bin < bins; bin += 1) {
      const power = Math.hypot(real[bin], imag[bin]) / FFT;
      db[offset + bin] = 20 * Math.log10(power + 1e-8);
    }
  }
  return { rate, hop, columns, bins, db, duration: length / rate, fft: FFT };
}

function transform(real, imag) {
  const n = real.length;
  for (let i = 1, j = 0; i < n; i += 1) {
    let bit = n >> 1;
    for (; j & bit; bit >>= 1) j ^= bit;
    j ^= bit;
    if (i < j) {
      const swapReal = real[i];
      real[i] = real[j];
      real[j] = swapReal;
      const swapImag = imag[i];
      imag[i] = imag[j];
      imag[j] = swapImag;
    }
  }
  for (let len = 2; len <= n; len <<= 1) {
    const angle = (-2 * Math.PI) / len;
    const stepReal = Math.cos(angle);
    const stepImag = Math.sin(angle);
    for (let i = 0; i < n; i += len) {
      let weightReal = 1;
      let weightImag = 0;
      for (let k = 0; k < len / 2; k += 1) {
        const evenReal = real[i + k];
        const evenImag = imag[i + k];
        const oddIndex = i + k + len / 2;
        const oddReal = real[oddIndex] * weightReal - imag[oddIndex] * weightImag;
        const oddImag = real[oddIndex] * weightImag + imag[oddIndex] * weightReal;
        real[i + k] = evenReal + oddReal;
        imag[i + k] = evenImag + oddImag;
        real[oddIndex] = evenReal - oddReal;
        imag[oddIndex] = evenImag - oddImag;
        const nextReal = weightReal * stepReal - weightImag * stepImag;
        weightImag = weightReal * stepImag + weightImag * stepReal;
        weightReal = nextReal;
      }
    }
  }
}
