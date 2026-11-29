---
run: schiele/0224
at: 2026-11-29T12:56:24.042Z
mode: publish
agent: publish
model: claude:claude-opus-5-5
target: docs/publish/reflex-mother-and-the-fleet-a-three-tier-voice-architecture-PUB.html
template: publish
prompt-sha: 5daa1ca8284a
template-sha: 504034559b06
commit: e394ecd
attachments: []
read:
  - AGENTS.md
  - prompts/builtin/examples/publication.md
  - docs/context/GLOSSARY.md
  - docs/context/ARCH.md
  - docs/specs/active/autobot-edge-control-plane-SPEC.md
  - docs/specs/active/autobot-gpu-inference-server-SPEC.md
  - config/autobot.toml
  - docs/specs/active/agent-sessions-SPEC.md
outcome: success
usage:
  input: 175208
  output: 31933
  peak: 70133
  window: 1000000
cost: 0
---

Okay, write me a document, my very first published document about this application, partly to teach me just what it is we built. I think that the focus I want to make this first publication is in describing the relationship between the application layers we are offering here. The three-tiered solution of the first tier being simple phrase capture for root-level procedural control functions and root functions that we can bind somewhat dangerously but with voice confirmations to control the basic runtime and flow of the application using your voice That's the wake-word and that's that first level of second-word capture and the way it's working right now might even be unintended but it's functioning perfectly where you have to utter the wake-word immediately followed within five seconds by the the command word and actually I found it has to be pretty quick so pretty much back-to-back and that's ideal because that actually makes it much harder to accidentally say because he won't do anything that first wake-word won't do anything without a second action phrase and then all of those action phrases with very few exceptions are going to ask for confirmation unless it's a silent background task we can absolutely add those two one-shot tasks that don't take confirmation that run on the same thing would be very handy to have and making it super simple and simply based on word capture makes it unencumbered by any of the sessions that we then have it managing because ultimately we will be spawning agent sessions and so we're going to want this to be stateful so that we know when we are operating at level one which is unintelligent word capture then any query that doesn't match one of those word captures will fall back to tier two which I haven't actually built this in the spec yet but we're going to give a different personality part of this integration is to not hide the layers but actually show the layers through personalities because people can naturally understand them so the first layer is going to have a voice that will be the current one, that Joe, medium voice for now but we're going to work on voices as we go then the second layer is going to have a female voice and she's going to be called mother and that's what we're going to call the large language model that we have built internally we don't have a good name for it yet so that will be its name so as soon as she responds then she will suddenly be running on the large language model and we're going to work on giving her as many tools as is realistic for a local model to directly operate and then it part of its prompt and job will be to know what tier three agents or services exist that it can call and that gets into the third tier which are the cloud services, so the end result and those cloud services could be additional agent levels so we will absolutely have ADK and we'll be able to build a Gemini agent or more than one with different models if we need to to do different persistent tasks and I can imagine that mother's job will be to open the data source because we will persist the data locally and mother's job will be to make sure that it has the tier three service is given the context that needs to operate and it will save the responses into a local persistent data store of our choosing, we just haven't designed any of that yet so we persist state for certain agents so if we have a list agent then the list will probably exist as a JSON file and that JSON file probably exists, will exist in a Google Cloud storage bucket and it would be mother's job to have a list of when it's to conduct somebody to the list making agent for example it would know then to have a pre-configured cloud storage bucket related to that application that it would pass along with it so it passes the metadata but it does not store the control plane it usually should pass some kind of a storage resource to the tier three agents so ideally it is controlling the state with the configuration metadata but not actually saving the state we should be keeping state somewhere more durable and so that's it every other service will act similarly we will have Google Maps because we already have that configured so we can do some maps type lookup and we can add more services from here so that's the intended flow of this application so write me a like an article introducing this three-tiered model oh and not for nothing since we're voice response the tier three agents might not need their own voice if we're just using them as utility agents I don't think we're passing through to a third session but if we are if we're going to be passing to another agent chat session then we would in that case choose a different personality for it however we did it but for now that's not in scope right now the agents we have in scope at the third tier are just the utilities and they return data through so the voice of the agent still remains mother

I haven't thought through any kind of a brand voice yet. This is just a home project, so it doesn't need to be much. I like to have fun with things. Hence, choosing to call the central large language model we are running mother. That's kind of a fun aliens reference. I wouldn't want the style to look like aliens, because I know that's immediately going to be dark, like the alien ships when in fact when I think of aliens, first think of that lighted up computer console room where they talk to mother, and the old tiny 70s screen interface. Stylistically, I think more of 2001, a space odyssey, because I like a bright and crisp structural theme for publications. Just riff on that, but don't go gloss, drippy, alien head style that is what I'm trying to avoid.

otherwise be graphical if you can, this is an educational introductory for anyone who wants to understand how the system works because I think the it's it so far is already behaving exactly as intended having those those simpler procedural controls wrapping the sessions is really handy and I think there's a lot we can do with that modality adding that around an existing model that can then call and manage much more complex models I think that really is a very effective design that could propel lots of different applications

I'm also wondering if this is already a design pattern yet, and if maybe it should be. Clearly it needs a ton of refinement, but the three-tier model makes a lot of sense to me.

Okay, so let's write this up and target it to a, like, my colleague, peers, so since I work at Google and I'm a customer engineer, that I would focus it on other customer engineers. People have been developing with this, and are all sharing and trading different patterns as to how they've built solutions that work. This one seems like it has promise.

and let's take advantage of the medium that we're publishing to. We're publishing to HTML so you can make it a little interactive if it helps describe the process better. So let's see what you can come up with.
