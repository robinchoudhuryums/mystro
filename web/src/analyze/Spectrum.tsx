import type { AnalysisPage } from '../api/types'
import { F_HIGH, F_LOW, GRID_HZ, area, domain, hz, line, offset, outside, xOf } from './chart'
import styles from './Spectrum.module.css'

const W = 1000
const H = 320

/** Tonal balance: the mix and master against the reference, or the genre's range. */
export function Spectrum({ page }: { page: AnalysisPage }) {
  const { freqs_hz: freqs, levels_db: levels, curve } = page.spectrum
  const series = [...Object.values(levels), ...(curve ? [curve.p25_db, curve.p75_db] : [])]
  const range = domain(series)
  const lines = Array.from({ length: (range[1] - range[0]) / 10 + 1 }, (_, i) => (i * 10 * H) / (range[1] - range[0]))
  const flagged = page.bands.map((band) => outside(band, page.band_threshold_db)).filter((text): text is string => text !== null)
  const yardstick = curve ? `the range of ${curve.references} references` : 'the reference'
  const summary = flagged.length ? flagged.join('; ') : 'every band is within the threshold'

  return (
    <div className={styles.chart}>
      <div className={styles.legend}>
        <span>
          <i className={styles.keyMix} />
          This mix
        </span>
        {levels.master && (
          <span>
            <i className={styles.keyMaster} />
            The master
          </span>
        )}
        {curve ? (
          <span>
            <i className={styles.keyRange} />
            Where your references sit
          </span>
        ) : (
          levels.reference && (
            <span>
              <i className={styles.keyReference} />
              The reference
            </span>
          )
        )}
      </div>
      <svg
        role="img"
        aria-label={`Spectrum of the mix against ${yardstick}: ${summary}.`}
        viewBox={`0 0 ${W} ${H}`}
        preserveAspectRatio="none"
        className={styles.plot}
      >
        {lines.map((y) => (
          <line key={y} x1={0} x2={W} y1={y} y2={y} className={styles.grid} />
        ))}
        {GRID_HZ.map((mark) => (
          <line key={mark} x1={xOf(mark) * W} x2={xOf(mark) * W} y1={0} y2={H} className={styles.grid} />
        ))}
        {curve && <path d={area(curve.freqs_hz, curve.p75_db, curve.p25_db, range, W, H)} className={styles.range} />}
        {curve && <path d={line(curve.freqs_hz, curve.median_db, range, W, H)} className={styles.median} />}
        {!curve && levels.reference && <path d={line(freqs, levels.reference, range, W, H)} className={styles.reference} />}
        {levels.master && <path d={line(freqs, levels.master, range, W, H)} className={styles.master} />}
        {levels.mix && <path d={line(freqs, levels.mix, range, W, H)} className={styles.mix} />}
      </svg>
      <div aria-hidden="true" className={styles.axis}>
        {[F_LOW, ...GRID_HZ, F_HIGH].map((mark) => (
          <span key={mark} style={{ left: `${xOf(mark) * 100}%` }}>
            {hz(mark)}
          </span>
        ))}
      </div>
      <p className="small muted">
        Level at each frequency in Hz, relative to each file's own loudness, so they compare at equal loudness. One
        line is 10 dB.
      </p>
      <table className={styles.bands}>
        <caption className="label">Each band against {yardstick}, in dB</caption>
        <thead>
          <tr>
            <th scope="col">Band</th>
            {page.bands.map((band) => (
              <th key={band.name} scope="col">
                {band.label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {(['mix', 'master'] as const).map(
            (role) =>
              (role === 'mix' || levels.master) && (
                <tr key={role}>
                  <th scope="row">{role === 'mix' ? 'Mix' : 'Master'}</th>
                  {page.bands.map((band) => {
                    const delta = offset(band, role)
                    const out = delta !== null && Math.abs(delta) >= page.band_threshold_db
                    return (
                      <td key={band.name} className={out ? styles.out : undefined}>
                        {delta === null ? 'n/a' : `${delta > 0 ? '+' : ''}${delta.toFixed(1)}`}
                      </td>
                    )
                  })}
                </tr>
              ),
          )}
        </tbody>
      </table>
      {flagged.length > 0 && (
        <ul className={styles.flagged}>
          {flagged.map((text) => (
            <li key={text}>{text}</li>
          ))}
        </ul>
      )}
    </div>
  )
}
