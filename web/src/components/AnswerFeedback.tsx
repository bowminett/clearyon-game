import type { GuessResult } from '../api'
import { bandEmoji } from '../share'

type Props = { result: GuessResult; isLast: boolean; onNext: () => void }

export function AnswerFeedback({ result, isLast, onNext }: Props) {
  const { band, player } = result
  const detail = result.timed_out
    ? 'The clock beat you.'
    : `${player?.name}, one of ${result.valid_answer_count} valid answers.`

  return (
    <section className={`screen feedback band-${band.key}`}>
      <p className="band-emoji" aria-hidden>
        {bandEmoji(band.key)}
      </p>
      <h2 className="band-label">{band.label}!</h2>
      <p className="band-points">+{band.points}</p>
      <p>{detail}</p>
      <button type="button" className="primary" onClick={onNext} autoFocus>
        {isLast ? 'Full time: see results' : 'Next tackle'}
      </button>
    </section>
  )
}
