import type { SeasonJob } from '@/lib/off-season';

/** A resting crop's dated job as a sentence, then when the weather first suits
 *  it (`suitableDayText`). Today's headline and the Spray page both show this. */
export function SeasonJobText({ job, weather }: { job: SeasonJob; weather: string | null }) {
  return (
    <>
      {job.open ? 'Optional now' : job.spray ? 'Next spray,' : 'Next'} for {job.names}:{' '}
      <strong>
        {job.does[0].toLowerCase()}
        {job.does.slice(1)}
      </strong>
      {job.open ? '' : ` from ${job.from}`}.{weather && ` ${weather}`}
    </>
  );
}
