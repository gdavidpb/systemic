/-! Proof blocks for `inv_refund_once_holds` on `guarded-elsewhere-fix.json`
    (refund guarded to `paid`, both events deduplicated after success).
    `model_to_lean.py check` reads only the two blocks below. -/

-- BEGIN LEMMAS
def P (s : Sys) : Prop :=
  ∀ j, s.once_refund_refund j ≤ (if s.seen_refund.contains j then 1 else 0)

theorem P_step (s : Sys) (x : Step) (h : P s) : P (step s x) := by
  cases x with
  | «ev_refund» i =>
    by_cases hs : i ∈ s.seen_refund
    · simpa [step, hs] using h
    · by_cases hp : s.status = Status.«paid»
      · intro j
        have hj := h j
        by_cases hji : j = i
        · subst hji
          simp_all [step, do_refund]
        · have hj' : s.once_refund_refund j ≤ (if j ∈ s.seen_refund then 1 else 0) := by
            simpa using hj
          simp only [P, step, do_refund, hs, hp] at hj' ⊢
          simp [hji]
          split at hj' <;> simp_all
      · simpa [step, do_refund, hs, hp] using h
  | «ev_payment» i =>
    by_cases hs : i ∈ s.seen_payment
    · simpa [step, hs] using h
    · by_cases hp : s.status = Status.«issued» ∨ s.status = Status.«overdue»
      · simpa [step, do_pay, hs, hp, P] using h
      · simpa [step, do_pay, hs, hp] using h
  | «op_issue» =>
    by_cases hp : s.status = Status.«draft» <;> simpa [step, do_issue, hp, P] using h
  | «op_mark_overdue» =>
    by_cases hp : s.status = Status.«issued» <;> simpa [step, do_mark_overdue, hp, P] using h
  | «op_void» =>
    by_cases hp : s.status = Status.«issued» ∨ s.status = Status.«overdue» <;>
      simpa [step, do_void, hp, P] using h

theorem P_run (xs : List Step) : ∀ s, P s → P (xs.foldl step s) := by
  induction xs with
  | nil => intro s h; exact h
  | cons x xs ih => intro s h; exact ih _ (P_step s x h)

theorem P_init : P init := by
  intro j; simp [init]

-- END LEMMAS

-- BEGIN PROOF refund_once
  intro xs i
  have h := P_run xs init P_init i
  simp only [run]
  split at h <;> omega
-- END PROOF refund_once
