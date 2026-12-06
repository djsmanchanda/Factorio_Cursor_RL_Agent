-- Path: verification/belt/Main.lean | Purpose: Prove soundness of a belt route certificate checker.
import Lean

namespace BeltVerification

open Lean

structure Tile where
  x : Int
  y : Int
  deriving DecidableEq, FromJson, Repr

inductive Direction where
  | north | east | south | west
  deriving DecidableEq, FromJson

def Direction.shift (direction : Direction) (tile : Tile) (distance : Int) : Tile :=
  match direction with
  | .north => { tile with y := tile.y - distance }
  | .east => { tile with x := tile.x + distance }
  | .south => { tile with y := tile.y + distance }
  | .west => { tile with x := tile.x - distance }

def Direction.distance (direction : Direction) (start finish : Tile) : Int :=
  match direction with
  | .north => start.y - finish.y
  | .east => finish.x - start.x
  | .south => finish.y - start.y
  | .west => start.x - finish.x

inductive BeltKind where
  | surface | input | output
  deriving DecidableEq, FromJson

structure Belt where
  tile : Tile
  direction : Direction
  kind : BeltKind
  deriving DecidableEq, FromJson

-- All belts are of the same tier. World includes new placements and existing
-- same-tier belts that could affect a claimed underground pairing.
structure Certificate where
  reach : Nat
  world : List Belt
  source : Tile
  destination : Tile
  steps : List Tile
  deriving FromJson

def beltAt (world : List Belt) (tile : Tile) : Option Belt :=
  world.find? (fun belt => belt.tile == tile)

def SurfaceStep (first second : Belt) : Prop :=
  (first.kind = .surface ∨ first.kind = .output) ∧
  first.direction.shift first.tile 1 = second.tile ∧
  ((second.kind = .surface ∧ second.direction.shift second.tile 1 ≠ first.tile) ∨
   (second.kind = .input ∧ second.direction = first.direction))

instance (first second : Belt) : Decidable (SurfaceStep first second) := by
  unfold SurfaceStep
  infer_instance

def EligibleTunnel (reach : Nat) (entry exit : Belt) : Prop :=
  let distance := entry.direction.distance entry.tile exit.tile
  entry.kind = .input ∧ exit.kind = .output ∧ entry.direction = exit.direction ∧
  0 < distance ∧ distance ≤ (reach : Int) ∧
  entry.direction.shift entry.tile distance = exit.tile

instance (reach : Nat) (entry exit : Belt) : Decidable (EligibleTunnel reach entry exit) := by
  unfold EligibleTunnel
  infer_instance

-- A conservative pairing rule. Both endpoints must have a unique candidate.
def TunnelStep (cert : Certificate) (entry exit : Belt) : Prop :=
  EligibleTunnel cert.reach entry exit ∧
  cert.world.filter (fun other => decide (EligibleTunnel cert.reach entry other)) = [exit] ∧
  cert.world.filter (fun other => decide (EligibleTunnel cert.reach other exit)) = [entry]

instance (cert : Certificate) (entry exit : Belt) : Decidable (TunnelStep cert entry exit) := by
  unfold TunnelStep
  infer_instance

def Edge (cert : Certificate) (first second : Tile) : Prop :=
  match beltAt cert.world first, beltAt cert.world second with
  | some firstBelt, some secondBelt =>
    SurfaceStep firstBelt secondBelt ∨ TunnelStep cert firstBelt secondBelt
  | _, _ => False

instance (cert : Certificate) (first second : Tile) : Decidable (Edge cert first second) := by
  unfold Edge
  split <;> infer_instance

inductive Reachable (cert : Certificate) : Tile → Tile → Prop where
  | here {tile : Tile} : (beltAt cert.world tile).isSome = true → Reachable cert tile tile
  | step {first next last : Tile} :
      Edge cert first next → Reachable cert next last → Reachable cert first last

def checkWalk (cert : Certificate) (current : Tile) : List Tile → Except String Unit
  | [] =>
    if current = cert.destination ∧ (beltAt cert.world current).isSome = true then
      .ok ()
    else
      .error "path does not finish on an occupied destination tile"
  | next :: rest =>
    if Edge cert current next then
      checkWalk cert next rest
    else
      .error s!"no modeled belt connection from ({current.x}, {current.y}) to ({next.x}, {next.y})"

def verify (cert : Certificate) : Except String Unit :=
  if cert.reach = 0 then
    .error "underground reach must be positive"
  else if (cert.world.map Belt.tile).Nodup then
    checkWalk cert cert.source cert.steps
  else
    .error "multiple belts occupy the same tile"

theorem checkWalk_sound (cert : Certificate) (current : Tile) (steps : List Tile)
    (accepted : checkWalk cert current steps = .ok ()) :
    Reachable cert current cert.destination := by
  induction steps generalizing current with
  | nil =>
    simp only [checkWalk] at accepted
    split at accepted
    next finish =>
      obtain ⟨same, occupied⟩ := finish
      exact same ▸ Reachable.here occupied
    next => contradiction
  | cons next rest ih =>
    simp only [checkWalk] at accepted
    split at accepted
    next edge => exact Reachable.step edge (ih next accepted)
    next => contradiction

/-- A successful check entails unique belt tiles and reachability in the model. -/
theorem verify_sound (cert : Certificate) (accepted : verify cert = .ok ()) :
    (cert.world.map Belt.tile).Nodup ∧ Reachable cert cert.source cert.destination := by
  unfold verify at accepted
  split at accepted
  next => contradiction
  next =>
    split at accepted
    next unique => exact ⟨unique, checkWalk_sound cert cert.source cert.steps accepted⟩
    next => contradiction

def readCertificate (path : String) : IO (Except String Certificate) := do
  let source ← IO.FS.readFile path
  return (Json.parse source).bind fromJson?

end BeltVerification

def main (args : List String) : IO UInt32 := do
  let [path] := args | do
    IO.eprintln "usage: beltcheck CERTIFICATE.json"
    return 2
  let parsed ← BeltVerification.readCertificate path
  match parsed with
  | .error reason =>
    IO.eprintln s!"invalid certificate: {reason}"
    return 2
  | .ok cert =>
    match BeltVerification.verify cert with
    | .error reason =>
      IO.eprintln reason
      return 1
    | .ok () =>
      IO.println "belt route accepted"
      return 0
