# Demo walkthrough

Appa has died, and the family is going through his records. The bank statement shows three ₹2,000 payments to Malligai Jewellers. May and June have gold scheme receipts. July has none. Was it another instalment?

This walkthrough answers that with the fictional sample case. It takes about five minutes and works with or without keys.

## Before you start

1. [Run the app](README.md#run-the-full-app) and open <http://localhost:8765>. Use Chrome or Edge if you want to speak your questions.
2. Choose **Explore demo**, then open **Appa’s financial records**.

To start again at any point, go to **Case settings → Reset sample**.

## Trace the July payment

**1. See what needs attention.** The overview's **Payment to check** card shows ₹2,000 to Malligai Jewellers on 5 July 2026.

**2. Ask about it.** Choose **Speak** and say “Which payment needs a receipt?” Select the check mark to stop the microphone, review or correct the transcript, then press **Send**. You can also type the question or choose **Needs a receipt**. The answer names the July payment and says what kind of receipt to look for.

**3. Open the evidence.** Choose **View 1 matching transaction** and select the payment. Under **Source records**, open the bank statement. The cited row is marked.

**4. Add a receipt that doesn't match.** Go to **Documents → Add receipt with another reference**. In **Transactions**, find the 5 July payment under **Transaction activity**. Open it and select **Reference differs**. The differing reference leaves the payment unconfirmed even though the amounts match.

**5. Add the receipt that does.** In **Chats**, open the chat for that question. Choose **Add July demo receipt**.

**6. See the answer change.** Open the chat once more. The answer is marked **Updated with new evidence** and explains that the July payment was for a repair. Choose **Read aloud** to hear what changed. **View payment** shows both the statement row and the repair receipt. The answer then moves on to the next open payment, ₹750 to R. Kumar.

## Keep asking

Follow-up questions stay in their chat. To start a separate conversation, open **Chats** and type or dictate a question in the composer at the bottom.

To ask about specific payments, select them in **Transactions** and choose **Ask about selection**. The composer shows how many transactions are in scope. Follow-ups use those transactions until you choose **Search all records**.

| Ask or choose | What you get |
| --- | --- |
| “Show the July repair receipt” | Select the receipt citation in the answer to open the original at the cited line. |
| “Did Appa pay the gold scheme in July?” | The July payment is documented as a repair, not an instalment. |
| **Jeweller payments** | ₹6,000 in total: ₹4,000 in instalments and ₹2,000 for the repair, with a chart. |
| **Whom to contact** | The jeweller or scheme administrator, and what to take. |
| “Who received these monthly payments?” | Malligai Jewellers and R. Kumar. R. Kumar's purpose is still unknown. |
| “Did my father own shares, have insurance or owe anyone money?” | A possible dividend to follow up. No insurance or debt in these records. |
| “I don't know where to start” | The next open payment, the regular payments and the money received. |
| “What does the June receipt say?” | The amount, date, reference and purpose, with a link to the file. |
| “What was the biggest payment?” | The three ₹2,000 jeweller payments. |
| “Which payments should I be worried about?” | The payment to check first. |

To take the findings with you, open **More** under an answer and choose **Make visit note**. Save it, then choose **Preview export** in **Visit notes**.

## Ask in your own language

Choose **தமிழ்** or **हिन्दी** from the language button beside the question box, then ask:

- அப்பா தங்க சீட்டு பணம் கட்டினாரா?
- क्या पापा ने सोने की स्कीम का पैसा दिया था?

Answers come back in the language you chose. Buttons and evidence labels stay in English. Everyday mixed phrasing works too, such as “Appa gold chit ellaa maasamum kattinaara?”.

## Pause when you need to

Type or say “I'm feeling overwhelmed” and choose **Take a Moment**. **Talk to someone** lists emergency response (112) and Tele MANAS (14416). This stays out of the case's financial history.

## Try your own files

Choose **Switch workspace**, create a new one, and go to **Documents → Choose a file**. Upload these fictional files from [samples/](samples/) in order, and open the 2026 payment in **Transactions** after each:

| File | The 2026 payment |
| --- | --- |
| [fictional-statement.csv](samples/fictional-statement.csv) | Might be insurance. The statement has three yearly payments. |
| [fictional-receipt-different-reference.txt](samples/fictional-receipt-different-reference.txt) | Reference differs, so it stays unconfirmed. |
| [fictional-receipt-matching.txt](samples/fictional-receipt-matching.txt) | Insurance documented. |

Then ask “Appa account-la insurance payment irukka?”. All three payments are listed, and only the 2026 one has a receipt.

## About voice and keys

- With a Wispr Flow key, Tavomi records and transcribes in the app. Without one, Chrome and Edge use the browser's speech recognition, which sends the audio to the browser's speech service and needs an internet connection.
- In other browsers, type your question or use an installed Wispr Flow app.
- **Read aloud** uses the configured speech service when available. Tavomi falls back to device voices when the service is unavailable. Languages available on your device vary.
- With a Gloo or Groq key, the model answers every question: it picks from Tavomi's findings and tools, and can quote a document. Without a key, Tavomi's own rules answer. Amounts, dates and source links always come from the records.
- With a Gloo vision model, uploaded photos and scans are read by it. Without one, they are read on the server.

[Provider settings](README.md#providers-and-private-materials) lists the keys.
