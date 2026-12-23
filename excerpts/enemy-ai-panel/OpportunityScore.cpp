// Editor panel: explains in plain words why an enemy is or is not attacking.
// Made for the project's earlier Blueprint enemies, not the humanoid AI.
// Excerpt: it shows the logic and does not build on its own.

TArray<FScoreTerm> ComputeOpportunity(const FEnemySnapshot& E, const FDirectorSnapshot& D, double Now, double& OutScore, double AggressionOverride)
{
	TArray<FScoreTerm> Terms;
	const double Aggr = AggressionOverride >= 0.0 ? AggressionOverride : E.RT_Aggression;
	double Sum = 0.0;

	auto Add = [&Terms, &Sum](const TCHAR* Label, double Value, const FString& Because)
	{
		FScoreTerm T;
		T.Label = FText::FromString(Label);
		T.Value = Value;
		T.Because = FText::FromString(Because);
		T.bActive = !FMath::IsNearlyZero(Value);
		Terms.Add(T);
		Sum += Value;
	};

	Add(TEXT("Base"), 0.25, TEXT("Every enemy starts at 0.25."));
	Add(TEXT("Aggression"), 0.35 * Aggr, FString::Printf(TEXT("0.35 x RT_Aggression %s."), *Num(Aggr)));

	{
		const double Dist = E.DistanceToTarget;
		const double Min = E.Archetype.MinRange;
		const double Max = E.Archetype.MaxRange;
		if (Dist >= Min && Dist <= Max)
		{
			Add(TEXT("Range band"), 0.25, FString::Printf(TEXT("%s away: inside its comfort band (%s to %s)."), *Units(Dist), *Units(Min), *Units(Max)));
		}
		else if (Dist > Max)
		{
			const double V = -0.35 * FMath::Clamp((Dist - Max) / FMath::Max(Max, 1.0), 0.0, 1.0);
			Add(TEXT("Range band"), V, FString::Printf(TEXT("%s away, beyond MaxRange %s: -0.35 x clamp((distance - Max) / Max)."), *Units(Dist), *Units(Max)));
		}
		else
		{
			Add(TEXT("Range band"), -0.10, FString::Printf(TEXT("%s away: closer than MinRange %s."), *Units(Dist), *Units(Min)));
		}
	}

	Add(TEXT("Line of sight"), E.bHasLOS ? 0.15 : -0.60, E.bHasLOS ? TEXT("It can see the player.") : TEXT("It cannot see the player (no line of sight this think)."));
	Add(TEXT("Player reloading"), E.bTargetReloading ? 0.30 : 0.0, E.bTargetReloading ? TEXT("The player is reloading.") : TEXT("The player is not reloading."));
	Add(TEXT("Player sprinting"), E.bTargetSprinting ? 0.10 : 0.0, E.bTargetSprinting ? TEXT("The player is sprinting.") : TEXT("The player is not sprinting."));

	{
		const bool bApplies = E.bTargetAimingAtMe && Aggr < 0.8;
		FString Because;
		if (bApplies)
		{
			Because = FString::Printf(TEXT("The player is aiming at it (aim dot %s > 0.94) and RT_Aggression %s is below 0.8."), *Num(E.AimAtMeDot), *Num(Aggr));
		}
		else if (E.bTargetAimingAtMe)
		{
			Because = FString::Printf(TEXT("The player is aiming at it, but RT_Aggression %s is 0.8 or more, so it doesn't care."), *Num(Aggr));
		}
		else
		{
			Because = FString::Printf(TEXT("The player is not aiming at it (aim dot %s, needs > 0.94)."), *Num(E.AimAtMeDot));
		}
		Add(TEXT("Being aimed at"), bApplies ? -0.15 : 0.0, Because);
	}

	{
		const bool bFull = D.bValid && D.Attackers >= D.MaxAttackers;
		Add(TEXT("Attack slots"), bFull ? -0.35 : 0.0, D.bValid
			? FString::Printf(TEXT("Director attackers %d of %d slots%s."), D.Attackers, D.MaxAttackers, bFull ? TEXT(": all taken") : TEXT(""))
			: FString(TEXT("No director found.")));
	}

	{
		const double Since = Now - E.LastAttackTime;
		const bool bRecent = E.LastAttackTime > 0.0 && Since < 1.2;
		FString Because;
		if (bRecent)
		{
			Because = FString::Printf(TEXT("It attacked %s ago (penalty lasts 1.2 s)."), *Seconds(Since));
		}
		else if (E.LastAttackTime > 0.0)
		{
			Because = FString::Printf(TEXT("Last attack %s ago."), *Seconds(Since));
		}
		else
		{
			Because = TEXT("It has not attacked yet.");
		}
		Add(TEXT("Just attacked"), bRecent ? -0.20 : 0.0, Because);
	}

	Add(TEXT("Berserk"), E.bBerserk ? 0.30 : 0.0, E.bBerserk ? TEXT("It is berserk.") : TEXT("Not berserk."));
	Add(TEXT("Director: close in"), D.bAdaptCloseIn ? 0.10 : 0.0, D.bAdaptCloseIn ? TEXT("The director's AdaptCloseIn is on (you hit enemies from far away).") : TEXT("The director's AdaptCloseIn is off."));

	{
		const bool bDying = D.bValid && D.EnemyDeathsRecent > 1.5;
		Add(TEXT("Allies dying"), bDying ? -0.12 * (1.0 - Aggr) : 0.0, bDying
			? FString::Printf(TEXT("EnemyDeathsRecent %s is above 1.5: -0.12 x (1 - aggression)."), *Num(D.EnemyDeathsRecent))
			: FString::Printf(TEXT("EnemyDeathsRecent %s (penalty only above 1.5)."), *Num(D.EnemyDeathsRecent)));
	}

	OutScore = FMath::Clamp(Sum, 0.0, 1.0);
	return Terms;
}

TArray<FAttackEligibility> EvaluateAttacks(const FEnemySnapshot& E, double Now)
{
	TArray<FAttackEligibility> Out;
	const double Dist = E.DistanceToTarget;
	for (const FAttackInfo& A : E.Archetype.Attacks)
	{
		FAttackEligibility R;
		R.Name = A.DisplayName();
		R.AssetName = A.AssetName;
		R.Asset = A.Asset;
		R.bIsBest = E.SelBestAsset.IsValid() && A.Asset.IsValid() && E.SelBestAsset.Get() == A.Asset.Get();
		// The brain keeps CurrentAttack set after FinishAttack, so it only means "attacking now" while AttackPhase is set.
		R.bIsCurrent = E.IsAttacking() && E.CurrentAttack.Asset.IsValid() && A.Asset.IsValid() && E.CurrentAttack.Asset.Get() == A.Asset.Get();

		R.bInRange = Dist >= A.MinRange && Dist <= A.MaxRange;
		if (!R.bInRange)
		{
			if (Dist < A.MinRange)
			{
				R.Blockers.Add(FText::FromString(FString::Printf(TEXT("too close (%s away, usable from %s)"), *Units(Dist), *Units(A.MinRange))));
			}
			else
			{
				R.Blockers.Add(FText::FromString(FString::Printf(TEXT("too far (%s away, reaches %s)"), *Units(Dist), *Units(A.MaxRange))));
			}
		}
		if (A.bRequiresLOS && !E.bHasLOS)
		{
			R.Blockers.Add(FText::FromString(TEXT("needs line of sight")));
		}
		if (E.TargetSpeed < A.MinTargetSpeed)
		{
			R.Blockers.Add(FText::FromString(FString::Printf(TEXT("player too slow (%s cm/s, needs at least %s)"), *Num(E.TargetSpeed, 0), *Num(A.MinTargetSpeed, 0))));
		}
		if (E.TargetSpeed > A.MaxTargetSpeed)
		{
			R.Blockers.Add(FText::FromString(FString::Printf(TEXT("player too fast (%s cm/s, needs at most %s)"), *Num(E.TargetSpeed, 0), *Num(A.MaxTargetSpeed, 0))));
		}
		if (const double* End = E.CooldownEnd.Find(A.AttackName))
		{
			if (*End > Now)
			{
				R.CooldownLeft = *End - Now;
				R.Blockers.Add(FText::FromString(FString::Printf(TEXT("on cooldown for another %s"), *Seconds(R.CooldownLeft))));
			}
		}
		R.bUsable = R.Blockers.Num() == 0;

		const double Mid = (A.MinRange + A.MaxRange) * 0.5;
		const double Half = FMath::Max((A.MaxRange - A.MinRange) * 0.5, 1.0);
		const double Band = 1.0 - 0.3 * FMath::Clamp(FMath::Abs(Dist - Mid) / Half, 0.0, 1.0);
		const bool bRepeat = E.LastAttackAsset.IsValid() && A.Asset.IsValid() && E.LastAttackAsset.Get() == A.Asset.Get();
		R.Score = A.Weight * Band * (bRepeat ? (1.0 - E.Archetype.RepeatAttackPenalty) : 1.0);
		Out.Add(R);
	}
	return Out;
}
