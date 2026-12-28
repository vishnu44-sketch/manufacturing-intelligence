// 24-Dec (owner): the words that explain a page to somebody new to it - the one sentence beside the page title and the
// "How to use" panel (PageGuide.tsx draws them). ALL the texts are here: change them here only.
// Rules: simple everyday English, short lines, readable in about 30 seconds. *Name* = the name of a button, card or field
// exactly as the screen shows it (drawn bold; PageGuide.test.tsx checks that the name is really in the page's code, so a
// renamed button fails the test). No demo / simulated / synthetic words; only the Product Lifecycle page explains its own
// badges (Real / Simulated / Estimated / Predicted / Missing).

export type GuideKey = 'graph' | 'lifecycle' | 'maintenance' | 'cost' | 'costPump'
export type GuideTone = 'green' | 'amber' | 'orange' | 'red' | 'blue' | 'grey'

export interface PageGuideText {
  /** the sentence beside the title: at most about 15 words */
  line: string
  /** "What is this?": 1-2 short sentences */
  what: string
  /** "How to use it": 3-5 steps, one short line each */
  steps: string[]
  /** "What the colours / labels mean": a word of the screen, its meaning and its colour */
  labels?: { title: string; items: { name: string; text: string; tone: GuideTone }[] }
}

export const PAGE_GUIDES: Record<GuideKey, PageGuideText> = {
  graph: {
    line: 'See how your customers, orders, products, parts and suppliers are linked to each other.',
    what: 'Each card is one thing, such as a customer or a product. A line between two cards means they belong together.',
    steps: [
      'Type a name in *Search*, or press *Browse*, pick a list and click a card.',
      'That card stands in the middle, with everything linked to it around it. Click a card for its details, or a list to open it.',
      'Double-click a card, or press *Show connections*, to put it in the middle.',
      'Press *Back*, or double-click the card in the middle, to go one place back.',
      'Press *Full screen* for a bigger picture, or *Hide details* for more room.',
    ],
    labels: {
      title: 'Good to know',
      items: [
        { name: 'Card colour', text: 'the kind of card: all products have one colour, all customers another.', tone: 'grey' },
        { name: '*Trace*', text: 'follows one number, such as a serial or a lot, back to its start or on to the customer.', tone: 'grey' },
      ],
    },
  },
  lifecycle: {
    line: "Follow one pump from the customer's first enquiry to delivery, invoice and warranty.",
    what: "Each card is one stage, in order from 1 to 11. RFQ, the first one, is the customer's enquiry. The big number is the main figure of that stage.",
    steps: [
      'Press *Select product* and choose a pump.',
      'Click a stage card to see its figures and chart.',
      'Use the arrows at the top of that window to go to the next stage.',
      'Set *From* and *To* to see only some dates.',
      'Press *Show details* to see what is happening and what to do next.',
    ],
    labels: {
      title: 'What the colours and labels mean',
      items: [
        { name: 'Line on top of a card', text: 'green = on track, amber = watch, red = act now, blue = not reached yet.', tone: 'grey' },
        { name: '*Real*', text: "from the company's own records.", tone: 'green' },
        { name: '*Simulated*', text: 'fills a step where factory records are not connected yet. Not a factory fact.', tone: 'amber' },
        { name: '*Estimated*', text: 'a careful guess, not a booked figure.', tone: 'grey' },
        { name: '*Predicted*', text: 'worked out by the computer from past records. It can be wrong.', tone: 'blue' },
        { name: '*Missing*', text: 'no record was found. It does not mean zero.', tone: 'grey' },
      ],
    },
  },
  maintenance: {
    line: 'See which machines are running well and which ones need care.',
    what: 'The page checks the readings of every machine run, such as heat, speed and tool wear. A run that looks like a fault is marked as flagged.',
    steps: [
      'Click *Turning centre* or *Machining Centre* to see its machines.',
      'Click a machine to see its normal runs and its faults.',
      'Click a fault, then a run, to see the readings and charts.',
      'On the page of a machine type, *Failure forecast* shows the share of runs flagged: the last 6 months in 14-day steps, the next 14 days and up to 8 weeks ahead.',
      'Press *Back* to go one step back.',
    ],
    labels: {
      title: 'What the colours mean',
      items: [
        { name: '*Healthy*', text: '75% or more of the runs are normal.', tone: 'green' },
        { name: '*Watch*', text: '50 to 74% are normal. Keep an eye on it.', tone: 'amber' },
        { name: '*Needs care*', text: 'less than 50% are normal. Check this machine first.', tone: 'orange' },
        { name: 'Dashed line', text: 'the forecast: the usual level to expect. It does not tell the day of a fault.', tone: 'grey' },
      ],
    },
  },
  cost: {
    line: 'Estimate the cost of a pump or a part from its 3D drawing file.',
    what: 'You give a STEP file (3D drawing file). The page estimates the cost of the material, the machining and the bought parts. Assembly, overheads, profit and GST are not included.',
    steps: [
      'Choose *Whole pump* or *Single part*.',
      "Press *Choose the pump's STEP file* (for one part: *Choose a STEP file*).",
      'A whole pump takes about 45 seconds. Its own page then opens by itself.',
      'For one part, choose *Material*, *Route* and *Batch size*, then press *Estimate*.',
      'Pumps you added before are under *Your pumps*.',
    ],
    labels: {
      title: 'What the price labels mean',
      items: [
        { name: '*Market price*', text: 'found with sellers. Click it to see where and on which day.', tone: 'green' },
        { name: '*Estimate, to be confirmed*', text: 'a careful guess. Ask your supplier before you use it.', tone: 'amber' },
        { name: '*Your price*', text: 'a price you typed yourself.', tone: 'blue' },
      ],
    },
  },
  costPump: {
    line: 'See the estimated cost of this pump, in total and part by part.',
    what: 'The cost is an estimate of the material, the machining and the bought parts. Assembly, overheads, profit and GST are not included.',
    steps: [
      'Open *Full pump* and choose *2D drawing* or *3D model*. The cost stands beside the picture. In 3D, *Show sizes*, *Show numbers* and *Cut view* show more. The button with two arrows opens a picture full screen.',
      'Open *Parts* and click a part. It has the same two choices.',
      'Press *Back* to go one page back.',
      'On a part, open *Change material or price* to choose *Make* or *Buy* or type your own price. *Try a price* shows the cost with another price, without saving.',
      'Change *Pumps made together* to see the cost for another batch size.',
    ],
    labels: {
      title: 'What the price labels mean',
      items: [
        { name: '*Market price*', text: 'found with sellers. Click it to see where and on which day.', tone: 'green' },
        { name: '*Estimate, to be confirmed*', text: 'a careful guess. Ask your supplier before you use it.', tone: 'amber' },
        { name: '*Your price*', text: 'a price you typed yourself.', tone: 'blue' },
        { name: '*Not costed yet*', text: 'this part still needs a choice or a price, so the total is not complete.', tone: 'amber' },
      ],
    },
  },
}
