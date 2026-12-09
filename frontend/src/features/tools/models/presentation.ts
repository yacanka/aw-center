export interface PresentationSlide {
  id: string
  index: number
  image_url: string
  thumb_url: string | null
  updated_at: string
}

export interface PresentationSummary {
  id: string
  title: string
  status: 'pending' | 'converting' | 'ready' | 'failed'
  created_at: string
  conversion_job_id: string | null
  slide_count: number
  cover_url?: string | null
}

export interface Presentation extends Omit<PresentationSummary, 'slide_count'> {
  slides: PresentationSlide[]
}
