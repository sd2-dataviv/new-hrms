// WhatsApp / SMS providers in words: the System Console's Settings sets them (57), HR's Messaging shows them
export const PROVIDERS = [['test', 'Test mode (record only, nothing is sent)'], ['meta', 'WhatsApp Cloud API (Meta)'], ['twilio', 'Twilio (SMS or WhatsApp)'], ['off', 'Off']]
export const SMS_VIA = [['provider', 'The provider above (Twilio)'], ['android', 'An Android phone (SMS Gateway for Android)'], ['india', 'An Indian SMS provider with DLT (MSG91 / other)'], ['off', 'No SMS']]
export const PROVIDER_SHORT = { test: 'Test Mode', meta: 'WhatsApp Cloud API (Meta)', twilio: 'Twilio', off: 'Off' }

// "through twilio" / "not set up" for a channel from channels_ready
export const readyText = (ready, channel) => (ready?.[channel] ? `through ${ready[channel]}` : 'not set up')
