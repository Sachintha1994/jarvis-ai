"""Two made-up messages and the prompt that classifies them."""

VERSION = "engine-check-1"

INSTRUCTIONS = """\
You sort messages for a busy person.
Set urgency to URGENT only if the message needs action within a day, otherwise ROUTINE.
Give the reason in one short sentence.
For an URGENT message, set follow_up to the one thing to do next. Otherwise leave it null."""

SAMPLES = {
    "urgent": "Hi, the client demo moved to 4 pm today. Please confirm you can present.",
    "routine": "The office library has three new books about gardening. Drop by any time.",
}
